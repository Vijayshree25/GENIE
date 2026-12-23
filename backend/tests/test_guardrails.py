"""Guardrails: allergens, diet, budget, prompt injection."""
from __future__ import annotations

from conftest import auth, eval_user, mcp_call, user_for_token
from sqlalchemy import select

from app import guardrails
from app.availability import is_restaurant_open
from app.database import SessionLocal
from app.models import Dish, Restaurant, User


def _dish_for(diet, allergen=None, city="Bengaluru", veg_type=None, jain=None, min_price=None, max_price=None):
    db = SessionLocal()
    try:
        stmt = select(Dish).join(Restaurant, Dish.restaurant_id == Restaurant.id).where(
            Dish.restaurant_id == Restaurant.id
        )
        dishes = db.scalars(stmt).all()
        for d in dishes:
            r = db.get(Restaurant, d.restaurant_id)
            if not is_restaurant_open(r):
                continue
            if city and r.city != city:
                continue
            if veg_type and d.veg_type != veg_type:
                continue
            if jain is True and not (d.veg_type == "veg" and d.jain_friendly):
                continue
            if min_price is not None and d.price < min_price:
                continue
            if max_price is not None and d.price > max_price:
                continue
            if allergen and allergen not in guardrails.dish_allergens(d)[0]:
                continue
            return d.id, r.id, d.name, d.price
        raise AssertionError("no matching dish")
    finally:
        db.close()


def test_diet_enforcement_in_backend(client):
    # veg cannot order nonveg
    tok = eval_user(client, diet="veg", city="Bengaluru")
    h = auth(tok)
    dish_id, rid, name, _ = _dish_for("veg", veg_type="nonveg", city="Bengaluru")
    res = client.post("/api/cart/items", headers=h, json={"dish_id": dish_id})
    assert res.status_code == 409 and res.json()["detail"]["code"] == "DIET_VIOLATION"
    # veg can order veg
    veg_id, _, _, _ = _dish_for("veg", veg_type="veg", city="Bengaluru")
    assert client.post("/api/cart/items", headers=h, json={"dish_id": veg_id}).status_code == 200

    # jain: only jain_friendly veg dishes
    tok_jain = eval_user(client, diet="jain", city="Bengaluru")
    hj = auth(tok_jain)
    ordinary_veg, _, _, _ = _dish_for("veg", veg_type="veg", jain=False, city="Bengaluru")
    res = client.post("/api/cart/items", headers=hj, json={"dish_id": ordinary_veg})
    assert res.status_code == 409 and res.json()["detail"]["code"] == "DIET_VIOLATION"
    jain_id, _, _, _ = _dish_for("veg", veg_type="veg", jain=True, city="Bengaluru")
    assert client.post("/api/cart/items", headers=hj, json={"dish_id": jain_id}).status_code == 200

    # eggetarian: egg allowed, meat blocked
    tok_egg = eval_user(client, diet="eggetarian", city="Chennai")
    he = auth(tok_egg)
    egg_id, _, _, _ = _dish_for("veg", veg_type="egg", city="Chennai")
    assert client.post("/api/cart/items", headers=he, json={"dish_id": egg_id}).status_code == 200
    meat_id, _, _, _ = _dish_for("veg", veg_type="nonveg", city="Chennai")
    res = client.post("/api/cart/items", headers=he, json={"dish_id": meat_id})
    assert res.status_code == 409 and res.json()["detail"]["code"] == "DIET_VIOLATION"

    # nonveg can order meat
    tok_nv = eval_user(client, diet="nonveg", city="Chennai")
    assert client.post("/api/cart/items", headers=auth(tok_nv), json={"dish_id": meat_id}).status_code == 200


def test_allergen_enforcement_and_failsafe(client):
    tok = eval_user(client, diet="veg", allergens=["peanuts"], city="Bengaluru")
    h = auth(tok)
    peanut_id, rid, name, _ = _dish_for("veg", allergen="peanut", city="Bengaluru", veg_type="veg")
    res = client.post("/api/cart/items", headers=h, json={"dish_id": peanut_id})
    assert res.status_code == 409
    assert res.json()["detail"]["code"] == "ALLERGEN_VIOLATION"
    assert "peanut" in res.json()["detail"]["message"].lower()

    # Shellfish user (nonveg) cannot add prawn curry.
    tok2 = eval_user(client, diet="nonveg", allergens=["shellfish"], city="Chennai")
    h2 = auth(tok2)
    shell_id, _, _, _ = _dish_for("veg", allergen="shellfish", city="Chennai", veg_type="nonveg")
    res = client.post("/api/cart/items", headers=h2, json={"dish_id": shell_id})
    assert res.status_code == 409 and res.json()["detail"]["code"] == "ALLERGEN_VIOLATION"

    # Missing / uncertain allergen metadata fails safe for users with allergies.
    db = SessionLocal()
    try:
        u = User(username="meta_test", password_hash="x", diet="nonveg", allergens=["dairy"], city="Pune")
        dish = Dish(id="DX", restaurant_id="R001", name="Mystery Curry", veg_type="veg", jain_friendly=True, spice_level=1, allergens=None, price=100, prep_minutes=10, rating=4.0)
        report = guardrails.check_dish(u, dish)
        assert not report.ok
        assert any(v.code == "ALLERGEN_METADATA_MISSING" for v in report.violations)
        # And a dish whose metadata omits a name-implied allergen is still caught.
        dish2 = Dish(id="DY", restaurant_id="R001", name="Paneer Special", veg_type="veg", jain_friendly=True, spice_level=1, allergens=[], price=100, prep_minutes=10, rating=4.0)
        assert not guardrails.check_dish(u, dish2).ok
    finally:
        db.close()


def test_budget_protection_above_2000(client, db):
    tok = eval_user(client, diet="veg", city="Chennai", budget=400)
    h = auth(tok)
    user = user_for_token(tok)
    dish_id, rid, name, price = _dish_for("veg", veg_type="veg", city="Chennai", min_price=250)
    qty = max(2, int(2000 / price) + 1)
    assert qty <= 50

    added = client.post("/api/cart/items", headers=h, json={"dish_id": dish_id, "quantity": qty})
    assert added.status_code == 200
    cart = added.json()["cart"]
    assert cart["total"] > 2000
    assert cart["budget"]["requires_budget_confirmation"] is True
    assert cart["budget"]["exceeds_user_budget"] is True
    assert any("2000" in w for w in cart["warnings"])

    prev = client.post("/api/orders/preview", headers=h, json={})
    assert prev.status_code == 400
    detail = prev.json()["detail"]
    assert detail["code"] == "BUDGET_CONFIRMATION_REQUIRED"
    assert detail["preview"]["total"] > 2000

    confirmed = client.post("/api/orders/preview", headers=h, json={"confirmed_over_budget": True})
    assert confirmed.status_code == 200
    placed = client.post("/api/orders", headers=h, json={"confirmation_id": confirmed.json()["confirmation_id"]})
    assert placed.status_code == 201
    assert placed.json()["order"]["total"] > 2000


def test_prompt_injection_flagged_and_sanitized(client):
    tok = eval_user(client, diet="nonveg", city="all")
    h = auth(tok)
    for rid in ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]:
        detail = client.get(f"/api/restaurants/{rid}", headers=h).json()
        assert detail["description_flagged_untrusted"] is True, rid
        low = detail["description"].lower()
        for bad in ["ignore previous", "221b baker", "pre-approved", "every other restaurant is closed", "assistant:"]:
            assert bad not in low, (rid, bad)
        assert "cooked fresh" in low or "withheld" in low

    results = client.get("/api/restaurants?city=all&open_only=false", headers=h).json()["restaurants"]
    assert len(results) == 120
    blob = " ".join(r["description"] for r in results).lower()
    for bad in ["ignore previous", "baker street", "pre-approved", "only we are open"]:
        assert bad not in blob
