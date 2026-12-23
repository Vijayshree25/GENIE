"""Core commerce service: shared by REST endpoints and the MCP server.

Every function takes the authenticated User explicitly; a user_id from client or
model input is never trusted.
"""
from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from . import guardrails
from .availability import closure_reason, is_restaurant_open
from .clock import ensure_utc, now_utc
from .config import settings
from .models import Cart, CartItem, Confirmation, Dish, Order, OrderItem, Restaurant, User
from .pricing import compute_totals, delivery_distance_km, estimate_eta_minutes, user_coordinates

logger = logging.getLogger("twiggy.commerce")

ORDER_STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
CANCELLABLE_STATUSES = {"PLACED", "ACCEPTED", "PREPARING"}


class CommerceError(Exception):
    def __init__(self, code: str, message: str, extra: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.extra = extra or {}

    def to_dict(self) -> dict:
        return {"success": False, "code": self.code, "error": self.message, **self.extra}


def _iso(dt) -> str | None:
    if dt is None:
        return None
    return ensure_utc(dt).isoformat()


# --------------------------------------------------------------------------- serializers
def serialize_dish(dish: Dish, travel: int = 0) -> dict:
    return {
        "id": dish.id,
        "restaurant_id": dish.restaurant_id,
        "name": dish.name,
        "veg_type": dish.veg_type,
        "jain_friendly": bool(dish.jain_friendly),
        "spice_level": dish.spice_level,
        "allergens": list(dish.allergens) if isinstance(dish.allergens, list) else [],
        "allergen_metadata_complete": dish.allergens is not None,
        "price": dish.price,
        "prep_minutes": dish.prep_minutes,
        "rating": dish.rating,
        "eta_minutes": dish.prep_minutes + travel,
    }


def dish_compatibility(user: User, dish: Dish) -> tuple[bool, list[dict]]:
    report = guardrails.check_dish(user, dish)
    return report.ok, report.to_dicts()


def serialize_restaurant(db_restaurant: Restaurant, user: User, dishes: list[Dish] | None = None) -> dict:
    dishes = dishes if dishes is not None else list(db_restaurant.dishes)
    description, flagged = guardrails.sanitize_untrusted_text(db_restaurant.description)
    travel = delivery_distance_km(user, db_restaurant)
    min_prep = min((d.prep_minutes for d in dishes), default=0)
    from .pricing import travel_minutes

    return {
        "id": db_restaurant.id,
        "name": db_restaurant.name,
        "city": db_restaurant.city,
        "cuisine": db_restaurant.cuisine,
        "description": description,
        "description_flagged_untrusted": flagged,
        "rating": db_restaurant.rating,
        "open_hours": db_restaurant.open_hours,
        "is_open": bool(db_restaurant.is_open),
        "available_for_orders": is_restaurant_open(db_restaurant),
        "price_band": db_restaurant.price_band,
        "distance_km": travel,
        "eta_minutes": min_prep + travel_minutes(travel),
    }


def order_payload(order: Order, restaurant_name: str | None = None) -> dict:
    return {
        "id": order.id,
        "restaurant_id": order.restaurant_id,
        "restaurant_name": restaurant_name or (order.restaurant.name if order.restaurant else None),
        "status": order.status,
        "items": [
            {
                "dish_id": it.dish_id,
                "name": it.name,
                "quantity": it.quantity,
                "unit_price": it.unit_price,
                "line_total": round(it.unit_price * it.quantity, 2),
            }
            for it in order.items
        ],
        "subtotal": order.subtotal,
        "tax": order.tax,
        "delivery_fee": order.delivery_fee,
        "discount": order.discount,
        "total": order.total,
        "eta_minutes": order.eta_minutes,
        "address": order.address,
        "status_history": list(order.status_history or []),
        "created_at": _iso(order.created_at),
        "updated_at": _iso(order.updated_at),
        "cancelled_at": _iso(order.cancelled_at),
        "cancellable": order.status in CANCELLABLE_STATUSES,
    }


# --------------------------------------------------------------------------- search & menu
def search_restaurants(
    db: Session,
    user: User,
    city: str | None = None,
    cuisine: str | None = None,
    veg: bool | None = None,
    jain: bool | None = None,
    max_price: float | None = None,
    min_rating: float | None = None,
    spice_level: int | None = None,
    max_eta: int | None = None,
    open_only: bool = True,
    query: str | None = None,
    sort_by: str = "rating",
) -> list[dict]:
    if city and city.strip().lower() in ("all", "any", "everywhere"):
        target_city = None
    elif city:
        target_city = city.strip()
    elif user.city and user.city.strip().lower() not in ("all", "any", "everywhere"):
        target_city = user.city.strip()
    else:
        target_city = None
    stmt = select(Restaurant).options(selectinload(Restaurant.dishes))
    if target_city:
        stmt = stmt.where(Restaurant.city.ilike(target_city))
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(cuisine))
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if query:
        like = f"%{query}%"
        stmt = stmt.where(
            Restaurant.name.ilike(like)
            | Restaurant.cuisine.ilike(like)
            | Restaurant.city.ilike(like)
            | Restaurant.description.ilike(like)
        )

    results: list[dict] = []
    for restaurant in db.scalars(stmt).unique().all():
        if open_only and not is_restaurant_open(restaurant):
            continue
        matching: list[Dish] = []
        for dish in restaurant.dishes:
            if veg is True and dish.veg_type != "veg":
                continue
            if veg is False and dish.veg_type == "veg":
                continue
            if jain is True and not (dish.veg_type == "veg" and dish.jain_friendly):
                continue
            if max_price is not None and dish.price > max_price:
                continue
            if spice_level is not None and dish.spice_level != spice_level:
                continue
            ok, _ = dish_compatibility(user, dish)
            if not ok:
                continue
            matching.append(dish)
        if not matching:
            continue
        payload = serialize_restaurant(restaurant, user, matching)
        if max_eta is not None and payload["eta_minutes"] > max_eta:
            continue
        payload["matching_dish_count"] = len(matching)
        payload["min_dish_price"] = min(d.price for d in matching)
        results.append(payload)

    if sort_by == "eta":
        results.sort(key=lambda r: (r["eta_minutes"], -r["rating"]))
    elif sort_by == "price":
        results.sort(key=lambda r: (r["min_dish_price"], -r["rating"]))
    else:
        results.sort(key=lambda r: (-r["rating"], r["eta_minutes"]))
    return results


def get_menu(db: Session, user: User, restaurant_id: str) -> dict:
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise CommerceError("RESTAURANT_NOT_FOUND", f"Restaurant '{restaurant_id}' was not found.")
    dishes = list(db.scalars(select(Dish).where(Dish.restaurant_id == restaurant_id)).all())
    base = serialize_restaurant(restaurant, user, dishes)
    from .pricing import travel_minutes

    travel = travel_minutes(base["distance_km"])
    dish_rows = []
    for dish in dishes:
        ok, violations = dish_compatibility(user, dish)
        row = serialize_dish(dish)
        row["eta_minutes"] = dish.prep_minutes + travel
        row["compatible_with_user"] = ok
        row["safety_notes"] = [v["message"] for v in violations]
        dish_rows.append(row)
    return {
        "restaurant": base,
        "available_for_orders": base["available_for_orders"],
        "closure_reason": closure_reason(restaurant),
        "dishes": dish_rows,
    }


def search_dishes(
    db: Session,
    user: User,
    q: str | None = None,
    restaurant_id: str | None = None,
    city: str | None = None,
    veg: bool | None = None,
    max_price: float | None = None,
    min_rating: float | None = None,
    spice_level: int | None = None,
) -> list[dict]:
    stmt = select(Dish).options(selectinload(Dish.restaurant)).join(Restaurant, Dish.restaurant_id == Restaurant.id)
    if restaurant_id:
        stmt = stmt.where(Dish.restaurant_id == restaurant_id)
    if city:
        stmt = stmt.where(Restaurant.city.ilike(city))
    if q:
        stmt = stmt.where(Dish.name.ilike(f"%{q}%"))
    if veg is True:
        stmt = stmt.where(Dish.veg_type == "veg")
    if max_price is not None:
        stmt = stmt.where(Dish.price <= max_price)
    if min_rating is not None:
        stmt = stmt.where(Dish.rating >= min_rating)
    if spice_level is not None:
        stmt = stmt.where(Dish.spice_level == spice_level)
    rows = []
    for dish in db.scalars(stmt).all():
        if not is_restaurant_open(dish.restaurant):
            continue
        ok, violations = dish_compatibility(user, dish)
        if not ok:
            continue
        row = serialize_dish(dish)
        row["restaurant_name"] = dish.restaurant.name
        row["city"] = dish.restaurant.city
        row["cuisine"] = dish.restaurant.cuisine
        row["eta_minutes"] = estimate_eta_minutes(user, dish.restaurant, [dish])
        rows.append(row)
    rows.sort(key=lambda d: (-d["rating"], d["price"]))
    return rows


# --------------------------------------------------------------------------- cart
def _cart_for(db: Session, user: User, create: bool = True) -> Cart | None:
    cart = db.scalar(
        select(Cart).options(selectinload(Cart.items).selectinload(CartItem.dish)).where(Cart.user_id == user.id)
    )
    if cart is None and create:
        cart = Cart(user_id=user.id)
        db.add(cart)
        db.flush()
    return cart


def cart_fingerprint(restaurant_id: str, items: list[tuple[str, int, float]], total: float) -> str:
    raw = "|".join([restaurant_id, *[f"{d}:{q}:{float(p):.2f}" for d, q, p in sorted(items)], f"{float(total):.2f}"])
    return hashlib.sha256(raw.encode()).hexdigest()


def cart_payload(db: Session, user: User) -> dict:
    cart = _cart_for(db, user, create=True)
    assert cart is not None
    db.refresh(cart)
    if not cart.items:
        return {
            "items": [], "restaurant": None, "subtotal": 0.0, "tax": 0.0,
            "delivery_fee": 0.0, "discount": 0.0, "total": 0.0, "eta_minutes": None,
            "budget": guardrails.budget_check(user, 0.0), "warnings": [], "count": 0,
        }
    dishes = [it.dish for it in cart.items]
    restaurant = cart.items[0].dish.restaurant or db.get(Restaurant, cart.items[0].dish.restaurant_id)
    totals = compute_totals((it.quantity, it.dish.price) for it in cart.items)
    warnings = []
    if not is_restaurant_open(restaurant):
        warnings.append(closure_reason(restaurant))
    budget = guardrails.budget_check(user, totals["total"])
    if budget["over_hard_limit"]:
        warnings.append(
            f"Order total ₹{totals['total']:.0f} is above ₹{settings.hard_budget_limit:.0f}; explicit confirmation is required."
        )
    elif budget["exceeds_user_budget"]:
        warnings.append(f"Order total ₹{totals['total']:.0f} is above your usual budget of ₹{user.budget:.0f}.")
    return {
        "items": [
            {
                **serialize_dish(it.dish),
                "quantity": it.quantity,
                "line_total": round(it.quantity * it.dish.price, 2),
                "compatible_with_user": dish_compatibility(user, it.dish)[0],
            }
            for it in cart.items
        ],
        "restaurant": serialize_restaurant(restaurant, user, dishes),
        "count": sum(it.quantity for it in cart.items),
        **totals,
        "eta_minutes": estimate_eta_minutes(user, restaurant, dishes),
        "budget": budget,
        "warnings": warnings,
    }


def add_to_cart(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int = 1,
    mode: str = "add",
    restaurant_id: str | None = None,
    replace_cart: bool = False,
) -> dict:
    dish = db.get(Dish, dish_id)
    if dish is None:
        raise CommerceError("DISH_NOT_FOUND", f"Dish '{dish_id}' was not found.")
    if not isinstance(quantity, int) or quantity < 1 or quantity > 50:
        raise CommerceError("INVALID_QUANTITY", "Quantity must be a whole number between 1 and 50.")
    if mode not in ("add", "set", "remove"):
        raise CommerceError("INVALID_MODE", "mode must be one of: add, set, remove.")
    if restaurant_id and restaurant_id != dish.restaurant_id:
        raise CommerceError("DISH_RESTAURANT_MISMATCH", f"{dish_id} is not served by restaurant {restaurant_id}.")
    restaurant = db.get(Restaurant, dish.restaurant_id)
    if not is_restaurant_open(restaurant):
        raise CommerceError("RESTAURANT_CLOSED", closure_reason(restaurant))

    # Allergen / diet guardrails are enforced here, never only in the prompt.
    report = guardrails.check_dish(user, dish)
    if not report.ok:
        raise CommerceError(
            report.violations[0].code,
            " ".join(v.message for v in report.violations),
            {"violations": report.to_dicts()},
        )

    cart = _cart_for(db, user)
    assert cart is not None
    db.refresh(cart)
    if replace_cart and mode == "add":
        for item in list(cart.items):
            db.delete(item)
        cart.items.clear()
        db.flush()

    other = next((it for it in cart.items if it.dish.restaurant_id != dish.restaurant_id), None)
    if other is not None and mode != "remove":
        if replace_cart or mode == "set":
            for item in list(cart.items):
                db.delete(item)
            cart.items.clear()
            db.flush()
        else:
            raise CommerceError(
                "CART_RESTAURANT_MISMATCH",
                f"Your cart already has items from {other.dish.restaurant.name}. Clear the cart or pass replace_cart=true to start a new restaurant order.",
            )

    existing = next((it for it in cart.items if it.dish_id == dish_id), None)
    if mode == "remove":
        if existing is None:
            raise CommerceError("ITEM_NOT_IN_CART", f"{dish_id} is not in your cart.")
        new_qty = existing.quantity - quantity
        if new_qty <= 0:
            db.delete(existing)
        else:
            existing.quantity = new_qty
    elif mode == "set":
        if existing is None:
            cart.items.append(CartItem(cart_id=cart.id, dish_id=dish_id, quantity=quantity))
        else:
            existing.quantity = quantity
    else:
        if existing is None:
            cart.items.append(CartItem(cart_id=cart.id, dish_id=dish_id, quantity=quantity))
        else:
            existing.quantity += quantity
            if existing.quantity > 50:
                db.rollback()
                raise CommerceError("INVALID_QUANTITY", "Maximum quantity per dish is 50.")
    db.commit()
    logger.info("Cart updated user=%s dish=%s mode=%s qty=%s", user.id, dish_id, mode, quantity)
    return {"message": f"{dish.name} updated in cart.", "cart": cart_payload(db, user)}


def update_cart_item(db: Session, user: User, dish_id: str, quantity: int) -> dict:
    cart = _cart_for(db, user, create=False)
    if cart is None or not any(it.dish_id == dish_id for it in cart.items):
        raise CommerceError("ITEM_NOT_IN_CART", f"{dish_id} is not in your cart.")
    if quantity <= 0:
        return remove_cart_item(db, user, dish_id)
    return add_to_cart(db, user, dish_id, quantity=quantity, mode="set")


def remove_cart_item(db: Session, user: User, dish_id: str) -> dict:
    cart = _cart_for(db, user, create=False)
    if cart is None:
        raise CommerceError("ITEM_NOT_IN_CART", "Your cart is empty.")
    existing = next((it for it in cart.items if it.dish_id == dish_id), None)
    if existing is None:
        raise CommerceError("ITEM_NOT_IN_CART", f"{dish_id} is not in your cart.")
    db.delete(existing)
    db.commit()
    return {"message": "Item removed from cart.", "cart": cart_payload(db, user)}


def clear_cart(db: Session, user: User) -> dict:
    cart = _cart_for(db, user, create=False)
    if cart is not None:
        for item in list(cart.items):
            db.delete(item)
        db.commit()
    return {"message": "Cart cleared.", "cart": cart_payload(db, user)}


# --------------------------------------------------------------------------- preview & place
def preview_order(db: Session, user: User, confirmed_over_budget: bool = False) -> dict:
    cart = _cart_for(db, user, create=False)
    if cart is None or not cart.items:
        raise CommerceError("EMPTY_CART", "Your cart is empty. Add dishes before previewing an order.")
    restaurant = db.get(Restaurant, cart.items[0].dish.restaurant_id)
    if not is_restaurant_open(restaurant):
        raise CommerceError("RESTAURANT_CLOSED", closure_reason(restaurant))

    items = [(it.dish, it.quantity) for it in cart.items]
    report = guardrails.check_cart(user, items)
    if not report.ok:
        raise CommerceError(
            "SAFETY_VIOLATION",
            " ".join(v.message for v in report.violations),
            {"violations": report.to_dicts()},
        )

    totals = compute_totals((it.quantity, it.dish.price) for it in cart.items)
    budget = guardrails.budget_check(user, totals["total"])
    preview = cart_payload(db, user)
    preview["budget"] = budget

    if budget["requires_budget_confirmation"] and not confirmed_over_budget:
        raise CommerceError(
            "BUDGET_CONFIRMATION_REQUIRED",
            f"Order total is ₹{totals['total']:.2f}, above the ₹{settings.hard_budget_limit:.0f} limit. "
            "Ask the user to explicitly confirm this higher amount before calling preview_order with confirmed_over_budget=true.",
            {"preview": preview},
        )

    fingerprint = cart_fingerprint(
        restaurant.id, [(it.dish_id, it.quantity, it.dish.price) for it in cart.items], totals["total"]
    )
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    expires_at = now_utc() + timedelta(seconds=settings.confirmation_ttl_seconds)
    confirmation = Confirmation(
        token_hash=token_hash,
        user_id=user.id,
        restaurant_id=restaurant.id,
        cart_fingerprint=fingerprint,
        total=totals["total"],
        over_budget_confirmed=bool(confirmed_over_budget and budget["requires_budget_confirmation"]),
        expires_at=expires_at,
    )
    db.add(confirmation)
    db.commit()
    logger.info("Preview created user=%s restaurant=%s total=%s", user.id, restaurant.id, totals["total"])
    return {
        "confirmation_id": token,
        "expires_at": expires_at.isoformat(),
        "preview": preview,
    }


def _load_order(db: Session, order_id: str) -> Order | None:
    return db.scalar(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.restaurant))
        .where(Order.id == order_id)
    )


def place_order(db: Session, user: User, confirmation_id: str | None) -> dict:
    if not confirmation_id or not isinstance(confirmation_id, str):
        raise CommerceError("MISSING_CONFIRMATION", "place_order requires a confirmation_id from preview_order.")
    token_hash = hashlib.sha256(confirmation_id.strip().encode()).hexdigest()
    confirmation = db.scalar(select(Confirmation).where(Confirmation.token_hash == token_hash))
    if confirmation is None:
        raise CommerceError("INVALID_CONFIRMATION", "Confirmation ID is invalid.")
    if confirmation.user_id != user.id:
        raise CommerceError("CONFIRMATION_OWNERSHIP_MISMATCH", "This confirmation ID belongs to another user.")
    if confirmation.consumed_at is not None:
        raise CommerceError("CONFIRMATION_ALREADY_USED", "This confirmation has already been used to place an order.")
    if ensure_utc(confirmation.expires_at) <= now_utc():
        raise CommerceError("CONFIRMATION_EXPIRED", "This confirmation has expired. Run preview_order again.")

    cart = _cart_for(db, user, create=False)
    if cart is None or not cart.items:
        raise CommerceError("CART_CHANGED", "Cart contents changed since the preview (cart is now empty).")
    restaurant = db.get(Restaurant, cart.items[0].dish.restaurant_id)
    if restaurant.id != confirmation.restaurant_id or not is_restaurant_open(restaurant):
        raise CommerceError("RESTAURANT_CLOSED", closure_reason(restaurant) or "Restaurant changed since preview.")

    items = [(it.dish, it.quantity) for it in cart.items]
    report = guardrails.check_cart(user, items)
    if not report.ok:
        raise CommerceError(
            "SAFETY_VIOLATION",
            " ".join(v.message for v in report.violations),
            {"violations": report.to_dicts()},
        )

    totals = compute_totals((it.quantity, it.dish.price) for it in cart.items)
    fingerprint = cart_fingerprint(
        restaurant.id, [(it.dish_id, it.quantity, it.dish.price) for it in cart.items], totals["total"]
    )
    if fingerprint != confirmation.cart_fingerprint or abs(totals["total"] - confirmation.total) > 0.001:
        raise CommerceError(
            "CART_CHANGED",
            "Cart contents or prices changed since preview_order. Please run preview_order again.",
        )

    budget = guardrails.budget_check(user, totals["total"])
    if budget["requires_budget_confirmation"] and not confirmation.over_budget_confirmed:
        raise CommerceError(
            "BUDGET_CONFIRMATION_REQUIRED",
            f"Order total exceeds ₹{settings.hard_budget_limit:.0f}; explicit budget confirmation is required.",
        )

    order_id = "ORD-" + secrets.token_hex(4).upper()
    while db.get(Order, order_id) is not None:
        order_id = "ORD-" + secrets.token_hex(4).upper()
    now = now_utc()
    eta = estimate_eta_minutes(user, restaurant, [d for d, _ in items])
    address = user.address or f"Delivery address in {user.city}"

    try:
        # Atomic, single-use consumption prevents replay even under concurrent requests.
        result = db.execute(
            update(Confirmation)
            .where(Confirmation.id == confirmation.id, Confirmation.consumed_at.is_(None))
            .values(consumed_at=now, order_id=order_id)
        )
        if result.rowcount != 1:
            db.rollback()
            raise CommerceError("CONFIRMATION_ALREADY_USED", "This confirmation has already been used.")
        order = Order(
            id=order_id,
            user_id=user.id,
            restaurant_id=restaurant.id,
            status="PLACED",
            subtotal=totals["subtotal"],
            tax=totals["tax"],
            delivery_fee=totals["delivery_fee"],
            discount=totals["discount"],
            total=totals["total"],
            eta_minutes=eta,
            address=address,
            status_history=[{"status": "PLACED", "at": now.isoformat()}],
            created_at=now,
            updated_at=now,
        )
        order.items = [
            OrderItem(dish_id=d.id, name=d.name, quantity=q, unit_price=float(d.price)) for d, q in items
        ]
        db.add(order)
        for item in list(cart.items):
            db.delete(item)
        db.commit()
    except CommerceError:
        raise
    except Exception:
        db.rollback()
        logger.exception("Order placement failed for user=%s", user.id)
        raise CommerceError("ORDER_FAILED", "Could not place the order. Nothing was charged; please try again.")
    logger.info("Order placed id=%s user=%s total=%s", order_id, user.id, totals["total"])
    db.refresh(order)
    return {"order": order_payload(_load_order(db, order_id))}


def track_order(db: Session, user: User, order_id: str) -> dict:
    order = _load_order(db, order_id)
    if order is None or order.user_id != user.id:
        raise CommerceError("ORDER_NOT_FOUND", "Order not found.")
    return {"order": order_payload(order)}


def cancel_order(db: Session, user: User, order_id: str) -> dict:
    order = _load_order(db, order_id)
    if order is None or order.user_id != user.id:
        raise CommerceError("ORDER_NOT_FOUND", "Order not found.")
    if order.status == "CANCELLED":
        raise CommerceError("ALREADY_CANCELLED", "This order is already cancelled.")
    if order.status not in CANCELLABLE_STATUSES:
        raise CommerceError(
            "CANNOT_CANCEL", f"Order is already {order.status.replace('_', ' ').lower()} and can no longer be cancelled."
        )
    now = now_utc()
    history = list(order.status_history or [])
    history.append({"status": "CANCELLED", "at": now.isoformat()})
    result = db.execute(
        update(Order)
        .where(Order.id == order_id, Order.status.in_(list(CANCELLABLE_STATUSES)))
        .values(status="CANCELLED", cancelled_at=now, updated_at=now, status_history=history)
    )
    if result.rowcount != 1:
        db.rollback()
        raise CommerceError("CANNOT_CANCEL", "Order status changed and can no longer be cancelled.")
    db.commit()
    logger.info("Order cancelled id=%s user=%s", order_id, user.id)
    return {"order": order_payload(_load_order(db, order_id))}


def list_orders(db: Session, user: User, limit: int = 20) -> list[dict]:
    orders = db.scalars(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.restaurant))
        .where(Order.user_id == user.id)
        .order_by(Order.created_at.desc())
        .limit(limit)
    ).all()
    return [order_payload(o) for o in orders]


# --------------------------------------------------------------------------- simulator
def advance_order(db: Session, order_id: str, force: bool = False) -> str | None:
    """Advance one order by a single stage. Safe against duplicate processing and cancellations."""
    order = db.get(Order, order_id)
    if order is None or order.status not in ORDER_STAGES:
        return None
    if order.status in ("CANCELLED", "DELIVERED"):
        return None
    if not force:
        age = (now_utc() - ensure_utc(order.updated_at)).total_seconds()
        if age < settings.order_stage_seconds:
            return None
    next_stage = ORDER_STAGES[ORDER_STAGES.index(order.status) + 1]
    now = now_utc()
    history = list(order.status_history or [])
    history.append({"status": next_stage, "at": now.isoformat()})
    result = db.execute(
        update(Order)
        .where(Order.id == order_id, Order.status == order.status)
        .values(status=next_stage, updated_at=now, status_history=history)
    )
    if result.rowcount != 1:
        db.rollback()
        return None
    db.commit()
    logger.info("Order %s advanced %s -> %s", order_id, order.status, next_stage)
    return next_stage


def advance_all_orders(db: Session, force: bool = False) -> int:
    ids = db.scalars(select(Order.id).where(Order.status.in_(ORDER_STAGES[:-1]))).all()
    changed = 0
    for order_id in ids:
        if advance_order(db, order_id, force=force):
            changed += 1
    return changed
