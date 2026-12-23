"""Authentication, eval tokens and strict user isolation."""
from __future__ import annotations

import uuid

from conftest import auth, eval_user, user_for_token


def test_register_login_profile_and_duplicate(client):
    name = f"foodie_{uuid.uuid4().hex[:6]}"
    res = client.post("/api/auth/register", json={
        "username": name, "password": "secret123", "city": "mumbai", "diet": "veg",
        "allergens": ["peanuts"], "budget": 450, "address": "Bandra, Mumbai",
    })
    assert res.status_code == 201
    data = res.json()
    assert data["user"]["city"] == "Mumbai"
    assert data["user"]["diet"] == "veg"
    assert data["user"]["allergens"] == ["peanut"]
    token = data["token"]

    assert client.post("/api/auth/register", json={"username": name, "password": "secret123"}).status_code == 409
    assert client.post("/api/auth/login", json={"username": name, "password": "wrong"}).status_code == 401
    login = client.post("/api/auth/login", json={"username": name, "password": "secret123"})
    assert login.status_code == 200 and login.json()["token"]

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
