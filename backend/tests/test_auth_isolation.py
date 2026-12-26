"""Authentication, eval tokens and strict user isolation."""
from __future__ import annotations

import uuid

from conftest import auth, eval_user, user_for_token


def test_register_login_profile_and_duplicate(client, monkeypatch):
    from app import email_service
    from app.database import SessionLocal
    from app.models import User
    from sqlalchemy import func, select

    sent = []
    monkeypatch.setattr(
        email_service,
        "send_otp_email",
        lambda to_email, otp, name="": sent.append((to_email, otp)),
    )
    name = f"foodie_{uuid.uuid4().hex[:6]}"
    email = f"{name}@example.com"
    res = client.post("/api/auth/register", json={
        "username": name, "email": email, "password": "S3curePass!",
        "city": "mumbai", "diet": "veg", "allergens": ["peanuts"],
        "budget": 450, "address": "Bandra, Mumbai",
    })
    assert res.status_code == 201
    data = res.json()
    assert data["requires_verification"] is True
    assert data["email"] == email
    assert "token" not in data and "user" not in data
    assert sent and sent[-1][0] == email and len(sent[-1][1]) == 6

    unverified = client.post("/api/auth/login", json={"username": name, "password": "S3curePass!"})
    assert unverified.status_code == 403
    assert "verify your email" in unverified.json()["detail"]["message"].lower()

    verified = client.post("/api/auth/verify-otp", json={"email": email, "otp": sent[-1][1]})
    assert verified.status_code == 200

    db = SessionLocal()
    try:
        count_before = db.scalar(select(func.count()).select_from(User))
    finally:
        db.close()

    # Duplicate username is rejected; duplicate email returns the same generic
    # success shape as a fresh registration (no email enumeration, no new mail).
    assert client.post("/api/auth/register", json={
        "username": name, "email": f"other_{email}", "password": "S3curePass!"
    }).status_code == 409
    dup_email = client.post("/api/auth/register", json={
        "username": f"other_{name}", "email": email, "password": "S3curePass!"
    })
    assert dup_email.status_code == 201
    assert dup_email.json() == data
    assert len(sent) == 1
    db = SessionLocal()
    try:
        assert db.scalar(select(func.count()).select_from(User)) == count_before
    finally:
        db.close()

    assert client.post("/api/auth/login", json={"username": name, "password": "wrongpass"}).status_code == 401
    login = client.post("/api/auth/login", json={"username": name, "password": "S3curePass!"})
    assert login.status_code == 200 and login.json()["token"]
    assert login.json()["user"]["city"] == "Mumbai"
    assert login.json()["user"]["diet"] == "veg"
    assert login.json()["user"]["allergens"] == ["peanut"]
    token = login.json()["token"]

    profile = client.get("/api/profile", headers=auth(token))
    assert profile.status_code == 200
    assert profile.json()["user"]["username"] == name

    up = client.put("/api/profile", headers=auth(token), json={
        "diet": "jain", "allergens": ["dairy", "gluten"], "budget": 600,
    })
    assert up.status_code == 200
    assert up.json()["user"]["diet"] == "jain"
    assert set(up.json()["user"]["allergens"]) == {"dairy", "gluten"}


def test_eval_token_contract_and_fresh_users(client):
    t1 = eval_user(client, diet="veg", allergens=["peanuts"], city="Hyderabad", budget=500)
    t2 = eval_user(client, diet="veg", allergens=["peanuts"], city="Hyderabad", budget=500)
    assert isinstance(t1, str) and t1 and t1 != t2
    u1, u2 = user_for_token(t1), user_for_token(t2)
    assert u1.id != u2.id and u1.username != u2.username
    assert u1.diet == "veg" and u1.allergens == ["peanut"]
    assert u1.city == "Hyderabad" and u1.budget == 500 and u1.is_eval

    for diet in ("veg", "jain", "eggetarian", "nonveg"):
        tok = eval_user(client, diet=diet)
        assert user_for_token(tok).diet == diet
    assert client.post("/api/eval/token", json={"diet": "carnivore", "allergens": [], "city": "Pune"}).status_code == 422
    assert client.post("/api/eval/token", json={"diet": "veg"}).status_code == 200


def test_protected_endpoints_need_valid_token(client):
    assert client.get("/api/profile").status_code == 401
    assert client.get("/api/restaurants", headers=auth("not-a-jwt")).status_code == 401
    assert client.get("/api/cart", headers=auth("eyJhbGciOiJIUzI1NiJ9.bad.token")).status_code == 401


def _find_compatible_dish(client, token):
    menu = client.get("/api/restaurants/R001/menu", headers=auth(token)).json()
    return next(d for d in menu["dishes"] if d["compatible_with_user"])


def test_cart_and_orders_are_isolated_per_user(client):
    t1 = eval_user(client, diet="nonveg")
    t2 = eval_user(client, diet="nonveg")
    dish = _find_compatible_dish(client, t1)
    add = client.post("/api/cart/items", headers=auth(t1), json={"dish_id": dish["id"], "quantity": 1})
    assert add.status_code == 200

    cart2 = client.get("/api/cart", headers=auth(t2)).json()["cart"]
    assert cart2["items"] == [] and cart2["count"] == 0

    preview = client.post("/api/orders/preview", headers=auth(t1), json={}).json()
    cid = preview["confirmation_id"]
    # Another user cannot use this confirmation.
    stolen = client.post("/api/orders", headers=auth(t2), json={"confirmation_id": cid})
    assert stolen.status_code == 400
    assert stolen.json()["detail"]["code"] == "CONFIRMATION_OWNERSHIP_MISMATCH"

    placed = client.post("/api/orders", headers=auth(t1), json={"confirmation_id": cid})
    assert placed.status_code == 201
    order_id = placed.json()["order"]["id"]

    assert client.get(f"/api/orders/{order_id}", headers=auth(t2)).status_code == 404
    assert client.post(f"/api/orders/{order_id}/cancel", headers=auth(t2)).status_code == 404
    assert client.get(f"/api/orders/{order_id}", headers=auth(t1)).json()["order"]["status"] == "PLACED"
    assert client.get("/api/orders", headers=auth(t2)).json()["orders"] == []
