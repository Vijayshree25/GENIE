"""Two-stage onboarding: registration -> OTP verification -> profile setup."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import jwt
from sqlalchemy import select

from conftest import auth
from app import email_service, guardrails
from app.config import settings
from app.database import SessionLocal
from app.models import Dish, Restaurant, User


def _register_and_verify(client, monkeypatch, *, name="Asha Rao"):
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(
        email_service,
        "send_otp_email",
        lambda to_email, otp, name="": sent.append((to_email, otp)),
    )
    suffix = uuid.uuid4().hex[:8]
    email = f"onboard_{suffix}@example.com"
    password = "secret123"
    reg = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": password},
    )
    assert reg.status_code == 201, reg.text
    verified = client.post(
        "/api/auth/verify-otp", json={"email": email, "otp": sent[-1][1]}
    )
    assert verified.status_code == 200, verified.text
    data = verified.json()
    assert data["token"]
    assert data["user"]["is_verified"] is True
    assert data["user"]["onboarding_completed"] is False
    return {
        "email": email,
        "password": password,
        "token": data["token"],
        "user": data["user"],
    }


def _complete_onboarding(client, token):
    return client.put(
        "/api/profile",
        headers=auth(token),
        json={
            "city": "Pune",
            "area": "Baner",
            "address": "Flat 4, Baner Road",
            "food_preference": "veg",
            "allergens": ["peanut"],
            "other_allergies": "sesame",
            "dietary_preferences": ["jain"],
            "other_dietary_preference": "",
            "budget": 500,
            "complete_onboarding": True,
        },
    )


def test_registration_otp_profile_setup_persists_after_login(client, monkeypatch):
    reg = _register_and_verify(client, monkeypatch)

    setup = _complete_onboarding(client, reg["token"])
    assert setup.status_code == 200, setup.text
    user = setup.json()["user"]
    assert user["onboarding_completed"] is True
    assert user["city"] == "Pune"
    assert user["area"] == "Baner"
    assert user["address"] == "Flat 4, Baner Road"
    assert user["food_preference"] == "veg"
    assert user["diet"] == "jain"  # Jain dietary preference is enforced as the effective diet
    assert user["allergens"] == ["peanut"]
    assert user["other_allergies"] == "sesame"
    assert user["dietary_preferences"] == ["jain"]
    assert user["budget"] == 500

    # Protected app endpoints work with the verified token.
    assert client.get("/api/profile", headers=auth(reg["token"])).status_code == 200
    assert client.get("/api/restaurants", headers=auth(reg["token"])).status_code == 200

    # Logout/login (new request, no token reuse) returns the same persisted profile.
    login = client.post(
        "/api/auth/login",
        json={"username": reg["email"], "password": reg["password"]},
    )
    assert login.status_code == 200
    logged_in = login.json()["user"]
    assert logged_in["onboarding_completed"] is True
    assert logged_in["area"] == "Baner"
    assert logged_in["food_preference"] == "veg"
    assert logged_in["dietary_preferences"] == ["jain"]
    assert client.get("/api/profile", headers=auth(login.json()["token"])).json()["user"]["area"] == "Baner"


def test_incomplete_onboarding_is_rejected(client, monkeypatch):
    reg = _register_and_verify(client, monkeypatch)
    res = client.put(
        "/api/profile",
        headers=auth(reg["token"]),
        json={
            "city": "Pune",
            "food_preference": "veg",
            "budget": 500,
            "complete_onboarding": True,
        },
    )
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "ONBOARDING_INCOMPLETE"
    profile = client.get("/api/profile", headers=auth(reg["token"])).json()["user"]
    assert profile["onboarding_completed"] is False


def test_unverified_user_cannot_access_profile_endpoints(client, monkeypatch):
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(
        email_service,
        "send_otp_email",
        lambda to_email, otp, name="": sent.append((to_email, otp)),
    )
    email = f"unverified_{uuid.uuid4().hex[:8]}@example.com"
    reg = client.post(
        "/api/auth/register",
        json={"name": "Unverified", "email": email, "password": "secret123"},
    )
    assert reg.status_code == 201

    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == email))
        assert user is not None and user.is_verified is False
        token = jwt.encode(
            {
                "sub": str(user.id),
                "username": user.username,
                "iat": int(datetime.now(timezone.utc).timestamp()),
                "exp": int((datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp()),
            },
            settings.jwt_secret,
            algorithm=settings.jwt_algorithm,
        )
    finally:
        db.close()

    get_res = client.get("/api/profile", headers=auth(token))
    put_res = client.put("/api/profile", headers=auth(token), json={"city": "Pune"})
    assert get_res.status_code == 403
    assert put_res.status_code == 403
    assert get_res.json()["detail"]["code"] == "EMAIL_NOT_VERIFIED"


def test_backend_enforces_new_dietary_preferences(client, monkeypatch):
    # Dietary preferences saved from onboarding are enforced by guardrails, not just the UI.
    reg = _register_and_verify(client, monkeypatch)
    res = client.put(
        "/api/profile",
        headers=auth(reg["token"]),
        json={
            "city": "Bengaluru",
            "area": "Indiranagar",
            "food_preference": "veg",
            "dietary_preferences": ["gluten_free", "no_onion_garlic"],
            "budget": 500,
            "complete_onboarding": True,
        },
    )
    assert res.status_code == 200
    user = res.json()["user"]
    saved_prefs = set(user["dietary_preferences"])
    assert saved_prefs == {"gluten_free", "no_onion_garlic"}

    db = SessionLocal()
    try:
        dish = db.scalar(
            select(Dish).join(Restaurant, Dish.restaurant_id == Restaurant.id).where(
                Dish.veg_type == "veg"
            )
        )
        account = db.get(User, user["id"])
        # Gluten-free preference must block a dish whose data lists gluten.
        gluten_dish = Dish(
            id="TEST-GLUTEN",
            restaurant_id=dish.restaurant_id,
            name="Wheat Flatbread",
            veg_type="veg",
            jain_friendly=True,
            spice_level=1,
            allergens=["gluten"],
            price=100,
            prep_minutes=10,
            rating=4.0,
        )
        assert any(
            v.code == "ALLERGEN_VIOLATION"
            for v in guardrails.check_dish(account, gluten_dish).violations
        )
        # No-onion/garlic uses the conservative Jain-friendly dish guarantee.
        non_jain = Dish(
            id="TEST-ONION",
            restaurant_id=dish.restaurant_id,
            name="Onion Curry",
            veg_type="veg",
            jain_friendly=False,
            spice_level=1,
            allergens=[],
            price=100,
            prep_minutes=10,
            rating=4.0,
        )
        assert any(
            v.code == "DIETARY_PREFERENCE_VIOLATION"
            for v in guardrails.check_dish(account, non_jain).violations
        )
    finally:
        db.close()


def test_vegan_food_preference_blocks_dairy_and_nonveg(client, monkeypatch):
    reg = _register_and_verify(client, monkeypatch)
    res = client.put(
        "/api/profile",
        headers=auth(reg["token"]),
        json={
            "city": "Bengaluru",
            "area": "Koramangala",
            "food_preference": "vegan",
            "budget": 500,
            "complete_onboarding": True,
        },
    )
    assert res.status_code == 200
    user = res.json()["user"]
    assert user["food_preference"] == "vegan"
    assert user["diet"] == "vegan"

    db = SessionLocal()
    try:
        dish = db.scalar(
            select(Dish).join(Restaurant, Dish.restaurant_id == Restaurant.id).where(
                Dish.veg_type == "veg"
            )
        )
        account = db.get(User, user["id"])
        dairy_dish = Dish(
            id="TEST-DAIRY",
            restaurant_id=dish.restaurant_id,
            name="Paneer Bowl",
            veg_type="veg",
            jain_friendly=True,
            spice_level=1,
            allergens=["dairy"],
            price=100,
            prep_minutes=10,
            rating=4.0,
        )
        meat_dish = Dish(
            id="TEST-MEAT",
            restaurant_id=dish.restaurant_id,
            name="Chicken Curry",
            veg_type="nonveg",
            jain_friendly=False,
            spice_level=2,
            allergens=[],
            price=150,
            prep_minutes=15,
            rating=4.0,
        )
        assert not guardrails.check_dish(account, dairy_dish).ok
        assert any(
            v.code == "DIET_VIOLATION"
            for v in guardrails.check_dish(account, meat_dish).violations
        )
    finally:
        db.close()
