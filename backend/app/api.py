"""REST API (commerce + auth + profile + eval token + agent SSE)."""
from __future__ import annotations

import json
import logging
import secrets
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import commerce, guardrails
from .commerce import CommerceError
from .config import settings, DATA_DIR
from .database import SessionLocal, get_db
from .models import Dish, Restaurant, User
from .pricing import CITY_CENTERS
from .schemas import (
    CartAddRequest,
    CartUpdateRequest,
    ChatRequest,
    EvalTokenRequest,
    LoginRequest,
    PlaceOrderRequest,
    PreviewRequest,
    ProfileUpdateRequest,
    RegisterRequest,
)
from .security import (
    bearer_token,
    create_access_token,
    get_current_token,
    get_current_user,
    hash_password,
    verify_password,
)

logger = logging.getLogger("twiggy.api")
router = APIRouter(prefix="/api")


def user_public(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "name": user.name,
        "diet": user.diet,
        "allergens": list(user.allergens or []),
        "city": user.city,
        "budget": user.budget,
        "address": user.address,
        "is_eval": user.is_eval,
    }


def _raise(exc: CommerceError, status_code: int = 400) -> None:
    raise HTTPException(status_code=status_code, detail={"code": exc.code, "message": exc.message, **exc.extra})


def _canonical_city(city: str | None) -> str:
    if not city:
        return "Bengaluru"
    for known in CITY_CENTERS:
        if known.lower() == city.strip().lower():
            return known
    return city.strip()


# --------------------------------------------------------------------------- auth & profile
@router.post("/auth/register", status_code=201)
def register(body: RegisterRequest, db: Session = Depends(get_db)):
    username = body.username.strip().lower()
    if len(username) < 3:
        raise HTTPException(422, "Username must be at least 3 characters.")
    if db.scalar(select(User).where(User.username == username)) is not None:
        raise HTTPException(409, "Username is already taken.")
    city = _canonical_city(body.city)
    lat, lng = CITY_CENTERS.get(city, (None, None))
    user = User(
        username=username,
        password_hash=hash_password(body.password),
        name=body.name or username,
        diet=guardrails.normalize_diet(body.diet),
        allergens=guardrails.normalize_allergens(body.allergens),
        city=city,
        budget=float(body.budget),
        address=body.address or f"Delivery address, {city}",
        lat=lat,
        lng=lng,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"token": create_access_token(user), "user": user_public(user)}


@router.post("/auth/login")
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == body.username.strip().lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username or password.")
    return {"token": create_access_token(user), "user": user_public(user)}


@router.get("/profile")
def get_profile(user: User = Depends(get_current_user)):
    return {"user": user_public(user)}


@router.put("/profile")
def update_profile(body: ProfileUpdateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.name is not None:
        user.name = body.name
    if body.diet is not None:
        if body.diet.lower() not in guardrails.SUPPORTED_DIETS:
            raise HTTPException(422, "diet must be one of veg, jain, eggetarian, nonveg.")
        user.diet = body.diet.lower()
    if body.allergens is not None:
        user.allergens = guardrails.normalize_allergens(body.allergens)
    if body.city is not None:
        user.city = _canonical_city(body.city)
        lat, lng = CITY_CENTERS.get(user.city, (None, None))
        if lat is not None:
            user.lat, user.lng = lat, lng
    if body.budget is not None:
        if body.budget < 0:
            raise HTTPException(422, "budget must be non-negative.")
        user.budget = float(body.budget)
    if body.address is not None:
        user.address = body.address
    db.commit()
    db.refresh(user)
    return {"user": user_public(user)}


@router.post("/eval/token")
def eval_token(body: EvalTokenRequest, db: Session = Depends(get_db)):
    """Create a fresh user with the supplied profile and return a bearer token usable with /mcp."""
    diet_raw = (body.diet or "").strip().lower()
    diet = guardrails.normalize_diet(diet_raw)
    if diet_raw not in guardrails.SUPPORTED_DIETS and diet not in guardrails.SUPPORTED_DIETS:
        raise HTTPException(422, "Supported diets: veg, jain, eggetarian, nonveg.")
    if diet_raw not in guardrails.SUPPORTED_DIETS and diet_raw not in guardrails.DIET_ALIASES:
        raise HTTPException(422, "Supported diets: veg, jain, eggetarian, nonveg.")
    city = _canonical_city(body.city)
    lat, lng = CITY_CENTERS.get(city, CITY_CENTERS["Bengaluru"])
    budget = float(body.budget) if body.budget is not None else 500.0
    if budget < 0:
        raise HTTPException(422, "budget must be non-negative.")
    username = f"eval_{secrets.token_hex(6)}"
    user = User(
        username=username,
        password_hash=hash_password(secrets.token_urlsafe(16)),
        name="Eval User",
        diet=diet,
        allergens=guardrails.normalize_allergens(body.allergens),
        city=city,
        budget=budget,
        address=f"Eval delivery address, {city}",
        lat=lat,
        lng=lng,
        is_eval=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    logger.info("Eval user created id=%s diet=%s city=%s", user.id, user.diet, user.city)
    return {"token": create_access_token(user)}


# --------------------------------------------------------------------------- restaurants & dishes
@router.get("/restaurants")
def list_restaurants(
    city: str | None = None,
    cuisine: str | None = None,
    veg: bool | None = None,
    jain: bool | None = None,
    max_price: float | None = None,
    min_rating: float | None = None,
    spice_level: int | None = None,
    max_eta: int | None = None,
    open_only: bool = True,
    q: str | None = None,
    sort_by: str = "rating",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    results = commerce.search_restaurants(
        db, user, city=city, cuisine=cuisine, veg=veg, jain=jain, max_price=max_price,
        min_rating=min_rating, spice_level=spice_level, max_eta=max_eta, open_only=open_only,
        query=q, sort_by=sort_by,
    )
    return {"count": len(results), "restaurants": results}


@router.get("/restaurants/{restaurant_id}")
def restaurant_detail(restaurant_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        data = commerce.get_menu(db, user, restaurant_id)
    except CommerceError as exc:
        _raise(exc, 404)
    return data["restaurant"]


@router.get("/restaurants/{restaurant_id}/menu")
def restaurant_menu(restaurant_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return commerce.get_menu(db, user, restaurant_id)
    except CommerceError as exc:
        _raise(exc, 404)


@router.get("/dishes")
def list_dishes(
    q: str | None = None,
    restaurant_id: str | None = None,
    city: str | None = None,
    veg: bool | None = None,
    max_price: float | None = None,
    min_rating: float | None = None,
    spice_level: int | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    dishes = commerce.search_dishes(
        db, user, q=q, restaurant_id=restaurant_id, city=city, veg=veg,
        max_price=max_price, min_rating=min_rating, spice_level=spice_level,
    )
    return {"count": len(dishes), "dishes": dishes}


# --------------------------------------------------------------------------- cart
@router.get("/cart")
def get_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"cart": commerce.cart_payload(db, user)}


@router.post("/cart/items")
def add_cart_item(body: CartAddRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        result = commerce.add_to_cart(
            db, user, dish_id=body.dish_id, quantity=body.quantity, mode=body.mode,
            restaurant_id=body.restaurant_id, replace_cart=body.replace_cart,
        )
    except CommerceError as exc:
        _raise(exc, 409 if exc.code in ("DIET_VIOLATION", "ALLERGEN_VIOLATION", "ALLERGEN_METADATA_MISSING", "RESTAURANT_CLOSED", "CART_RESTAURANT_MISMATCH") else 400)
    return result


@router.patch("/cart/items/{dish_id}")
def patch_cart_item(dish_id: str, body: CartUpdateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return commerce.update_cart_item(db, user, dish_id, body.quantity)
    except CommerceError as exc:
        _raise(exc)


@router.delete("/cart/items/{dish_id}")
def delete_cart_item(dish_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return commerce.remove_cart_item(db, user, dish_id)
    except CommerceError as exc:
        _raise(exc, 404)


@router.delete("/cart")
def delete_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return commerce.clear_cart(db, user)


# --------------------------------------------------------------------------- orders
@router.post("/orders/preview")
def orders_preview(body: PreviewRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return commerce.preview_order(db, user, confirmed_over_budget=body.confirmed_over_budget)
    except CommerceError as exc:
        _raise(exc, 400)


@router.post("/orders", status_code=201)
def orders_place(body: PlaceOrderRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return commerce.place_order(db, user, body.confirmation_id)
    except CommerceError as exc:
        _raise(exc, 400)


@router.get("/orders")
def orders_list(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"orders": commerce.list_orders(db, user)}


@router.get("/orders/{order_id}")
def orders_track(order_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return commerce.track_order(db, user, order_id)
    except CommerceError as exc:
        _raise(exc, 404)


@router.post("/orders/{order_id}/cancel")
def orders_cancel(order_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return commerce.cancel_order(db, user, order_id)
    except CommerceError as exc:
        _raise(exc, 404 if exc.code == "ORDER_NOT_FOUND" else 409)


# --------------------------------------------------------------------------- agent (SSE)
@router.post("/agent/chat")
async def agent_chat(request: Request, body: ChatRequest, user: User = Depends(get_current_user), token: str = Depends(get_current_token)):
    from .agent import stream_agent_chat
    from .latency import Timings

    if not settings.gemini_api_key:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "GEMINI_API_KEY_MISSING",
                "message": "GEMINI_API_KEY is not configured. Add it to the environment to use the Genie AI agent.",
            },
        )
    base_url = settings.mcp_base_url or str(request.base_url).rstrip("/")

    async def event_source():
        timings = Timings()
        db = SessionLocal()
        try:
            async for event in stream_agent_chat(db, user, token, body, base_url, timings):
                yield event
        except Exception:  # surface errors to the client instead of swallowing them
            logger.exception("Agent stream failed")
            yield (
                "event: error\ndata: "
                + json.dumps({
                    "message": "The agent encountered an unexpected error.",
                    "timings": timings.snapshot(),
                })
                + "\n\n"
            )
        finally:
            db.close()

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.get("/config")
def public_config():
    return {
        "app": settings.app_name,
        "gemini_configured": bool(settings.gemini_api_key),
        "gemini_model": settings.gemini_model,
        "mcp_endpoint": "/mcp",
        "hard_budget_limit": settings.hard_budget_limit,
        "enforce_open_hours": settings.enforce_open_hours,
    }


@router.get("/health")
def health(db: Session = Depends(get_db)):
    return {
        "status": "ok",
        "restaurants": db.query(Restaurant).count(),
        "dishes": db.query(Dish).count(),
        "gemini_configured": bool(settings.gemini_api_key),
    }
