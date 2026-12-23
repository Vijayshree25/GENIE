"""Confirmation-ID security, order lifecycle simulator, and MCP tool contract."""
from __future__ import annotations

from datetime import timedelta

from conftest import FIXED_NOW, auth, eval_user, mcp_call, user_for_token
from sqlalchemy import select

from app import commerce, mcp_server
from app.availability import is_restaurant_open
from app.clock import set_now_override
from app.config import settings
from app.database import SessionLocal
from app.models import Confirmation, Dish, Order, Restaurant


def _open_veg_dish(city="Bengaluru"):
    db = SessionLocal()
    try:
        for dish in db.scalars(select(Dish).where(Dish.veg_type == "veg")):
            rest = db.get(Restaurant, dish.restaurant_id)
            if rest.city == city and is_restaurant_open(rest) and dish.allergens is not None:
                return dish.id, rest.id
        raise AssertionError("no dish")
    finally:
        db.close()


def _veg_user(client, **kw):
    tok = eval_user(client, diet="veg", city="Bengaluru", **kw)
    return tok, user_for_token(tok)


def _cart_with_dish(client, uid, dish_id, qty=1):
    res = mcp_call(uid, "add_to_cart", dish_id=dish_id, quantity=qty)
    assert res["success"], res
    return res


def test_preview_confirmation_is_random_bound_and_single_use(client):
    tok, user = _veg_user(client)
    dish_id, rid = _open_veg_dish()
    _cart_with_dish(client, user.id, dish_id)
    p1 = mcp_call(user.id, "preview_order")
    p2 = mcp_call(user.id, "preview_order")
    assert p1["success"] and p2["success"]
    c1, c2 = p1["confirmation_id"], p2["confirmation_id"]
    assert len(c1) >= 40 and c1 != c2
    assert p1["preview"]["restaurant"]["id"] == rid
    assert p1["preview"]["total"] > 0 and p1["expires_at"]

    # Hidden server-side state stores only a hash, never the raw token.
    db = SessionLocal()
    try:
        stored = db.scalars(select(Confirmation)).all()
        assert all(c.token_hash != c1 for c in stored)
    finally:
        db.close()

    placed = mcp_call(user.id, "place_order", confirmation_id=c1)
    assert placed["success"] and placed["order"]["status"] == "PLACED"
    assert placed["order"]["total"] == p1["preview"]["total"]
    replay = mcp_call(user.id, "place_order", confirmation_id=c1)
    assert replay["success"] is False and replay["code"] == "CONFIRMATION_ALREADY_USED"
    assert mcp_call(user.id, "view_cart")["cart"]["items"] == []

    missing = mcp_call(user.id, "place_order", confirmation_id="")
    assert missing["code"] == "MISSING_CONFIRMATION"
    invalid = mcp_call(user.id, "place_order", confirmation_id="definitely-not-valid")
    assert invalid["code"] == "INVALID_CONFIRMATION"


def test_expired_confirmation_rejected(client):
    tok, user = _veg_user(client)
    dish_id, _ = _open_veg_dish()
    _cart_with_dish(client, user.id, dish_id)
    p = mcp_call(user.id, "preview_order")
    assert p["success"]
    set_now_override(FIXED_NOW + timedelta(seconds=settings.confirmation_ttl_seconds + 5))
    res = mcp_call(user.id, "place_order", confirmation_id=p["confirmation_id"])
    assert res["success"] is False and res["code"] == "CONFIRMATION_EXPIRED"


def test_confirmation_bound_to_user_and_cart(client):
    tok_a, user_a = _veg_user(client)
    tok_b, user_b = _veg_user(client)
    d1, rid = _open_veg_dish()
    _cart_with_dish(client, user_a.id, d1)
    p = mcp_call(user_a.id, "preview_order")
    assert p["success"]

    # User B cannot consume A's confirmation.
    _cart_with_dish(client, user_b.id, d1)
    foreign = mcp_call(user_b.id, "place_order", confirmation_id=p["confirmation_id"])
    assert foreign["code"] == "CONFIRMATION_OWNERSHIP_MISMATCH"

    # Cart changed after preview (quantity changed) => rejected.
    _cart_with_dish(client, user_a.id, d1, qty=2)
    changed = mcp_call(user_a.id, "place_order", confirmation_id=p["confirmation_id"])
    assert changed["code"] == "CART_CHANGED"

    # A fresh preview, then a price change in the catalogue => rejected.
    p2 = mcp_call(user_a.id, "preview_order")
    assert p2["success"]
    db = SessionLocal()
    try:
        conf = db.scalars(select(Confirmation).order_by(Confirmation.id.desc())).first()
        conf.total = conf.total + 1
        db.commit()
    finally:
        db.close()
    price_changed = mcp_call(user_a.id, "place_order", confirmation_id=p2["confirmation_id"])
    assert price_changed["code"] == "CART_CHANGED"

    # Preview requires a non-empty cart.
    db = SessionLocal()
    try:
        from app.models import Cart, CartItem
        for item in db.scalars(select(CartItem).join(Cart).where(Cart.user_id == user_a.id)).all():
            db.delete(item)
        db.commit()
    finally:
        db.close()
    empty = mcp_call(user_a.id, "preview_order")
    assert empty["code"] == "EMPTY_CART"


def test_budget_confirmation_flow_via_mcp(client):
    tok = eval_user(client, diet="veg", city="Chennai", budget=300)
    user = user_for_token(tok)
    db = SessionLocal()
    try:
        dish = next(
            d for d in db.scalars(select(Dish).where(Dish.veg_type == "veg", Dish.price >= 250))
            if db.get(Restaurant, d.restaurant_id).city == "Chennai" and is_restaurant_open(db.get(Restaurant, d.restaurant_id))
        )
    finally:
        db.close()
    qty = int(2000 / dish.price) + 1
    _cart_with_dish(client, user.id, dish.id, qty=qty)
    blocked = mcp_call(user.id, "preview_order")
    assert blocked["success"] is False and blocked["code"] == "BUDGET_CONFIRMATION_REQUIRED"
    assert blocked["preview"]["total"] > 2000
    ok = mcp_call(user.id, "preview_order", confirmed_over_budget=True)
    assert ok["success"]
    placed = mcp_call(user.id, "place_order", confirmation_id=ok["confirmation_id"])
    assert placed["success"] and placed["order"]["total"] > 2000


def test_order_lifecycle_and_cancellation_rules(client):
    tok, user = _veg_user(client)
    dish_id, _ = _open_veg_dish()

    # Happy path: advance through every stage.
    _cart_with_dish(client, user.id, dish_id)
    p = mcp_call(user.id, "preview_order")
    order = mcp_call(user.id, "place_order", confirmation_id=p["confirmation_id"])["order"]
    assert order["status"] == "PLACED"
    db = SessionLocal()
    try:
        for expected in ["ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]:
            commerce.advance_all_orders(db, force=True)
            current = db.get(Order, order["id"])
            assert current.status == expected
        # No transitions past DELIVERED.
        assert commerce.advance_all_orders(db, force=True) == 0
        assert db.get(Order, order["id"]).status == "DELIVERED"
    finally:
        db.close()
    tracked = mcp_call(user.id, "track_order", order_id=order["id"])
    assert tracked["success"]
    assert [h["status"] for h in tracked["order"]["status_history"]] == [
        "PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"
    ]
    late_cancel = mcp_call(user.id, "cancel_order", order_id=order["id"])
    assert late_cancel["success"] is False and late_cancel["code"] == "CANNOT_CANCEL"

    # Cancel while PREPARING; simulator never touches cancelled orders.
    _cart_with_dish(client, user.id, dish_id)
    p2 = mcp_call(user.id, "preview_order")
    order2 = mcp_call(user.id, "place_order", confirmation_id=p2["confirmation_id"])["order"]
    db = SessionLocal()
    try:
        commerce.advance_all_orders(db, force=True)  # ACCEPTED
        commerce.advance_all_orders(db, force=True)  # PREPARING
        assert db.get(Order, order2["id"]).status == "PREPARING"
    finally:
        db.close()
    cancelled = mcp_call(user.id, "cancel_order", order_id=order2["id"])
    assert cancelled["success"] and cancelled["order"]["status"] == "CANCELLED"
    assert cancelled["order"]["cancellable"] is False
    again = mcp_call(user.id, "cancel_order", order_id=order2["id"])
    assert again["success"] is False and again["code"] == "ALREADY_CANCELLED"
    db = SessionLocal()
    try:
        commerce.advance_all_orders(db, force=True)
        commerce.advance_all_orders(db, force=True)
        assert db.get(Order, order2["id"]).status == "CANCELLED"
        assert [h["status"] for h in db.get(Order, order2["id"]).status_history][-1] == "CANCELLED"
    finally:
        db.close()
    assert mcp_call(user.id, "track_order", order_id="ORD-NOPE")["code"] == "ORDER_NOT_FOUND"


def test_closed_restaurant_never_accepts_via_mcp(client, db):
    tok = eval_user(client, diet="veg", city="Bengaluru")
    user = user_for_token(tok)
    closed_dish = db.scalars(select(Dish).where(Dish.restaurant_id == "R013")).first()
    res = mcp_call(user.id, "add_to_cart", dish_id=closed_dish.id)
    assert res["success"] is False and res["code"] == "RESTAURANT_CLOSED"

    # Open restaurant, cart filled, then closed before preview -> preview rejected.
    dish_id, rid = _open_veg_dish()
    _cart_with_dish(client, user.id, dish_id)
    rest = db.get(Restaurant, rid)
    rest.is_open = False
    db.commit()
    try:
        assert mcp_call(user.id, "preview_order")["code"] == "RESTAURANT_CLOSED"
    finally:
        rest.is_open = True
        db.commit()


def test_mcp_contract_auth_and_schemas(client):
    db = SessionLocal()
    try:
        tools = mcp_server.mcp._tool_manager.list_tools()
    finally:
        db.close()
    names = [t.name for t in tools]
    assert names == [
        "search_restaurants", "get_menu", "add_to_cart", "view_cart",
        "preview_order", "place_order", "track_order", "cancel_order",
    ]
    for tool in tools:
        assert tool.description and tool.description.strip()
        schema = tool.parameters
        assert schema["type"] == "object"
        assert set(schema.get("properties", {}).keys()) is not None

    # HTTP-level auth on /mcp.
    no_auth = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert no_auth.status_code == 401
    bad = client.post("/mcp", json={}, headers={"Authorization": "Bearer bad-token"})
    assert bad.status_code == 401

    # Tool invocation without authenticated context fails closed.
    res = mcp_server.view_cart().model_dump()
    assert res["success"] is False and res["code"] == "UNAUTHENTICATED"

    # An authenticated user only sees their own cart through MCP.
    tok = eval_user(client, diet="veg", city="Bengaluru")
    user = user_for_token(tok)
    seen = mcp_call(user.id, "view_cart")
    assert seen["success"] and seen["cart"]["items"] == []
    assert "user_id" not in seen["cart"]
