"""Restaurant filtering, menu, ETA, closed restaurants and cart operations."""
from __future__ import annotations

from conftest import auth, eval_user, user_for_token
from app.pricing import compute_totals, haversine_km


def test_search_filters_and_dataset_counts(client):
    token = eval_user(client, diet="veg", city="Bengaluru")
    h = auth(token)
    res = client.get("/api/restaurants?city=Pune&cuisine=Chinese&min_rating=3.5", headers=h)
    assert res.status_code == 200
    data = res.json()
    assert data["count"] >= 1
    for r in data["restaurants"]:
        assert r["city"] == "Pune" and r["cuisine"] == "Chinese" and r["rating"] >= 3.5
        assert r["available_for_orders"] is True
        assert r["matching_dish_count"] >= 1

    # Closed restaurants never appear when open_only (default).
    ids = {r["id"] for r in client.get("/api/restaurants?city=all&open_only=true", headers=h).json()["restaurants"]}
    assert "R013" not in ids and "R026" not in ids and "R065" not in ids
    all_ids = {r["id"] for r in client.get("/api/restaurants?city=all&open_only=false", headers=h).json()["restaurants"]}
    assert {"R013", "R026", "R065"} <= all_ids

    veg_only = client.get("/api/restaurants?city=all&veg=true&min_rating=4.5", headers=h).json()["restaurants"]
    assert veg_only and all(r["matching_dish_count"] >= 1 and r["rating"] >= 4.5 for r in veg_only)
    chinese = client.get("/api/restaurants?city=all&cuisine=chinese&veg=true", headers=h).json()["restaurants"]
    assert chinese and all(r["cuisine"] == "Chinese" for r in chinese)

    jain = client.get("/api/restaurants?city=all&jain=true", headers=h).json()["restaurants"]
    assert jain, "expected Jain-friendly restaurants in the dataset"


def test_menu_and_eta_is_deterministic(client):
    token = eval_user(client, diet="nonveg", city="Bengaluru")
    h = auth(token)
    menu = client.get("/api/restaurants/R001/menu", headers=h).json()
    assert menu["restaurant"]["id"] == "R001"
    assert len(menu["dishes"]) == 25
    assert all(1 <= d["spice_level"] <= 5 or d["spice_level"] == 0 for d in menu["dishes"])

    r1 = next(r for r in client.get("/api/restaurants?city=all", headers=h).json()["restaurants"] if r["id"] == "R001")
    r2 = next(r for r in client.get("/api/restaurants?city=all", headers=h).json()["restaurants"] if r["id"] == "R001")
    assert r1["eta_minutes"] == r2["eta_minutes"]
    # ETA = min prep + distance-based travel (no randomness).
    from app.models import Restaurant
    from app.database import SessionLocal
    db = SessionLocal()
    try:
        rest = db.get(Restaurant, "R001")
        km = haversine_km(12.9716, 77.5946, rest.lat, rest.lng)
        import math
        travel = max(5, math.ceil(km / 22.0 * 60))
        min_prep = min(d["prep_minutes"] for d in menu["dishes"])
        assert r1["eta_minutes"] == min_prep + travel
    finally:
        db.close()

    max_eta = r1["eta_minutes"]
    eta_filtered = client.get(f"/api/restaurants?city=Bengaluru&max_eta={max_eta}", headers=h).json()["restaurants"]
    assert all(r["eta_minutes"] <= max_eta for r in eta_filtered)


def test_dish_search_filters(client):
    token = eval_user(client, diet="veg", allergens=["peanut"], city="Bengaluru")
    h = auth(token)
    res = client.get("/api/dishes?q=Peanut&city=Bengaluru", headers=h).json()
    assert res["count"] == 0, "allergen-restricted user must never see peanut dishes"
    res = client.get("/api/dishes?max_price=100&veg=true", headers=h).json()
    assert res["dishes"] and all(d["price"] <= 100 and d["veg_type"] == "veg" for d in res["dishes"])
    assert all("peanut" not in d["allergens"] for d in res["dishes"])


def test_cart_operations_and_server_side_totals(client):
    token = eval_user(client, diet="nonveg", city="Bengaluru")
    h = auth(token)
    menu = client.get("/api/restaurants/R001/menu", headers=h).json()
    d1, d2 = menu["dishes"][0], menu["dishes"][1]

    add = client.post("/api/cart/items", headers=h, json={"dish_id": d1["id"], "quantity": 1})
    assert add.status_code == 200
    cart = add.json()["cart"]
    expected = compute_totals([(1, d1["price"])])
    assert cart["subtotal"] == d1["price"]
    for k in ("subtotal", "tax", "delivery_fee", "discount", "total"):
        assert cart[k] == expected[k], k

    add2 = client.post("/api/cart/items", headers=h, json={"dish_id": d2["id"], "quantity": 2})
    cart = add2.json()["cart"]
    expected = compute_totals([(1, d1["price"]), (2, d2["price"])])
    assert cart["total"] == expected["total"] and cart["count"] == 3
    assert cart["tax"] == round(cart["subtotal"] * 0.05, 2)

    patch = client.patch(f"/api/cart/items/{d2['id']}", headers=h, json={"quantity": 1})
    assert patch.status_code == 200
    assert patch.json()["cart"]["count"] == 2

    removed = client.delete(f"/api/cart/items/{d2['id']}", headers=h)
    assert removed.status_code == 200
    assert removed.json()["cart"]["count"] == 1
    assert client.delete(f"/api/cart/items/{d2['id']}", headers=h).status_code == 404

    # Single-restaurant cart: adding another restaurant's dish is rejected unless replacing.
    other = client.post("/api/cart/items", headers=h, json={"dish_id": "D0026", "quantity": 1})  # R002
    assert other.status_code == 409
    replaced = client.post("/api/cart/items", headers=h, json={"dish_id": "D0026", "quantity": 1, "restaurant_id": "R002", "replace_cart": True})
    assert replaced.status_code == 200
    assert all(i["restaurant_id"] == "R002" for i in replaced.json()["cart"]["items"])

    cleared = client.delete("/api/cart", headers=h)
    assert cleared.json()["cart"]["items"] == [] and cleared.json()["cart"]["total"] == 0


def test_closed_restaurant_rejects_orders(client):
    token = eval_user(client, diet="veg", city="Bengaluru")
    h = auth(token)
    menu = client.get("/api/restaurants/R013/menu", headers=h).json()
    assert menu["available_for_orders"] is False
    dish = next(d for d in menu["dishes"] if d["compatible_with_user"])
    res = client.post("/api/cart/items", headers=h, json={"dish_id": dish["id"], "quantity": 1})
    assert res.status_code == 409
    assert res.json()["detail"]["code"] == "RESTAURANT_CLOSED"

    # An order already in the cart is rejected when the restaurant closes before preview.
    open_dish = next(d for d in client.get("/api/restaurants/R001/menu", headers=h).json()["dishes"] if d["compatible_with_user"])
    assert client.post("/api/cart/items", headers=h, json={"dish_id": open_dish["id"]}).status_code == 200
    from app.database import SessionLocal
    from app.models import Restaurant
    db = SessionLocal()
    try:
        r = db.get(Restaurant, "R001")
        r.is_open = False
        db.commit()
        prev = client.post("/api/orders/preview", headers=h, json={})
        assert prev.status_code == 400 and prev.json()["detail"]["code"] == "RESTAURANT_CLOSED"
        r.is_open = True
        db.commit()
    finally:
        db.close()


def test_outside_operating_hours_rejected(client):
    from datetime import datetime, timezone
    from app.clock import set_now_override
    # R001 opens 10:00-23:00 IST; set 03:00 IST (21:30 UTC previous day).
    set_now_override(datetime(2026, 12, 22, 21, 30, tzinfo=timezone.utc))
    token = eval_user(client, diet="nonveg", city="Bengaluru")
    h = auth(token)
    menu = client.get("/api/restaurants/R001/menu", headers=h).json()
    assert menu["available_for_orders"] is False
    dish = menu["dishes"][0]
    res = client.post("/api/cart/items", headers=h, json={"dish_id": dish["id"]})
    assert res.status_code == 409 and res.json()["detail"]["code"] == "RESTAURANT_CLOSED"
    ids = {r["id"] for r in client.get("/api/restaurants?city=all", headers=h).json()["restaurants"]}
    assert "R001" not in ids and "R010" not in ids  # R010 is 18:00-02:00, open at 03:00? 03:00 < 02:00? no -> closed
    assert "R010" not in ids


def test_money_rounding_and_discount_rules():
    t = compute_totals([(1, 343)])
    assert t == {"subtotal": 343, "tax": 17.15, "delivery_fee": 30.0, "discount": 0.0, "total": 390.15}
    t2 = compute_totals([(3, 300)])
    assert t2["subtotal"] == 900 and t2["delivery_fee"] == 0 and t2["discount"] == 90 and t2["tax"] == 45
    assert t2["total"] == 855
