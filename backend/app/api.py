"""REST API (commerce + auth + profile + eval token + agent SSE)."""
from __future__ import annotations

import hmac
import json
import logging
import secrets
from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import commerce, email_service, guardrails
from .clock import ensure_utc, now_utc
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
    ResendOtpRequest,
    VerifyOtpRequest,
)
from .security import (
    bearer_token,
    create_access_token,
    generate_otp,
    get_current_token,
    get_current_user,
    hash_otp,
    hash_password,
    verify_otp_hash,
    verify_password,
)

logger = logging.getLogger("twiggy.api")
router = APIRouter(prefix="/api")


def user_public(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "is_verified": user.is_verified,
        "name": user.name,
        "diet": user.diet,
        "food_preference": user.food_preference or ("veg" if user.diet == "jain" else user.diet),
        "allergens": list(user.allergens or []),
        "other_allergies": user.other_allergies or "",
        "dietary_preferences": list(user.dietary_preferences or []),
        "other_dietary_preference": user.other_dietary_preference or "",
        "city": user.city,
        "area": user.area or "",
        "budget": user.budget,
        "address": user.address,
        "onboarding_completed": bool(user.onboarding_completed),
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
def _issue_otp(user: User, now) -> str:
    """Generate a fresh OTP, store only its hash/expiry, and return the plain OTP."""
    otp = generate_otp()
    user.otp_hash = hash_otp(otp)
    user.otp_expires_at = now + timedelta(minutes=settings.otp_expiry_minutes)
    user.otp_attempts = 0
    user.otp_last_sent_at = now
    window_start = (
        ensure_utc(user.otp_window_started_at)
        if user.otp_window_started_at is not None
        else None
    )
    if window_start is None or (now - window_start) >= timedelta(hours=1):
        user.otp_window_started_at = now
        user.otp_sent_count = 0
    user.otp_sent_count = (user.otp_sent_count or 0) + 1
    return otp


def _send_verification_email(user: User, otp: str) -> None:
    try:
        email_service.send_otp_email(user.email or "", otp, user.name)
    except email_service.EmailDeliveryError:
        raise HTTPException(
            503,
            detail={
                "code": "EMAIL_DELIVERY_FAILED",
                "message": "Could not send the verification email. Please try again later.",
            },
        ) from None


REGISTER_RESPONSE_MESSAGE = (
    "If this email is eligible, we sent a 6-digit verification code to it."
)


@router.post("/auth/register", status_code=201)
def register(body: RegisterRequest, db: Session = Depends(get_db)):
    requested_username = (body.username or "").strip().lower()
    email = body.email.strip().lower()
    if requested_username and len(requested_username) < 3:
        raise HTTPException(422, "Username must be at least 3 characters.")
    if requested_username and db.scalar(
        select(User).where(User.username == requested_username)
    ) is not None:
        raise HTTPException(409, "Username is already taken.")
    generic_response = {
        "requires_verification": True,
        "email": email,
        "message": REGISTER_RESPONSE_MESSAGE,
    }
    if db.scalar(select(User).where(User.email == email)) is not None:
        # Never reveal whether an email is already registered, and do not send
        # unsolicited OTP mail on duplicate attempts.
        return generic_response
    if requested_username:
        username = requested_username
    else:
        base = "".join(
            ch if ch.isalnum() else "_" for ch in email.split("@")[0].lower()
        ).strip("_") or "user"
        if len(base) < 3:
            base = f"{base}_user"
        username = base[:30]
        if db.scalar(select(User).where(User.username == username)) is not None:
            username = f"{base[:24]}_{secrets.token_hex(2)}"
    city = _canonical_city(body.city)
    lat, lng = CITY_CENTERS.get(city, (None, None))
    user = User(
        username=username,
        email=email,
        is_verified=False,
        password_hash=hash_password(body.password),
        name=body.name or username,
        diet=guardrails.normalize_diet(body.diet),
        allergens=guardrails.normalize_allergens(body.allergens),
        city=city,
        budget=float(body.budget),
        address=body.address or "",
        lat=lat,
        lng=lng,
        onboarding_completed=False,
    )
    otp = _issue_otp(user, now_utc())
    db.add(user)
    try:
        _send_verification_email(user, otp)
    except HTTPException:
        db.rollback()
        raise
    db.commit()
    db.refresh(user)
    return generic_response


@router.post("/auth/verify-otp")
def verify_otp(body: VerifyOtpRequest, db: Session = Depends(get_db)):
    user = db.scalar(
        select(User).where(User.email == body.email).with_for_update()
    )
    if user is None:
        raise HTTPException(400, "Invalid email or verification code.")
    if user.is_verified:
        raise HTTPException(400, "Email is already verified.")
    if not user.otp_hash or not user.otp_expires_at:
        raise HTTPException(400, "Verification code has expired or is invalid. Request a new code.")
    now = now_utc()
    if ensure_utc(user.otp_expires_at) <= now:
        user.otp_hash = None
        user.otp_expires_at = None
        db.commit()
        raise HTTPException(400, "Verification code has expired. Request a new code.")
    if (user.otp_attempts or 0) >= settings.otp_max_attempts:
        raise HTTPException(429, "Too many incorrect attempts. Request a new verification code.")
    if not verify_otp_hash(body.otp, user.otp_hash):
        user.otp_attempts = (user.otp_attempts or 0) + 1
        if user.otp_attempts >= settings.otp_max_attempts:
            user.otp_hash = None
            user.otp_expires_at = None
            db.commit()
            raise HTTPException(
                400, "Too many incorrect attempts. Request a new verification code."
            )
        remaining = settings.otp_max_attempts - user.otp_attempts
        db.commit()
        raise HTTPException(
            400,
            detail={
                "code": "INVALID_OTP",
                "message": "Invalid verification code.",
                "attempts_remaining": remaining,
            },
        )
    user.is_verified = True
    user.otp_hash = None
    user.otp_expires_at = None
    user.otp_attempts = 0
    db.commit()
    db.refresh(user)
    return {
        "success": True,
        "message": "Email verified.",
        "token": create_access_token(user),
        "user": user_public(user),
    }


@router.post("/auth/resend-otp")
def resend_otp(body: ResendOtpRequest, db: Session = Depends(get_db)):
    # Always return the same public response so callers cannot learn whether an
    # email is unknown, already verified, or a real pending account.
    generic_response = {
        "success": True,
        "message": (
            "If an account with that email needs verification, a new code has been sent."
        ),
        "expires_in_seconds": settings.otp_expiry_minutes * 60,
        "resend_after_seconds": settings.otp_resend_cooldown_seconds,
    }
    user = db.scalar(
        select(User).where(User.email == body.email).with_for_update()
    )
    if user is None or user.is_verified:
        return generic_response

    # Cooldown and hourly limits remain enforced internally; a throttled
    # request does not send mail but still returns the generic response.
    now = now_utc()
    if user.otp_last_sent_at is not None:
        elapsed = (now - ensure_utc(user.otp_last_sent_at)).total_seconds()
        if elapsed < settings.otp_resend_cooldown_seconds:
            return generic_response
    window_start = (
        ensure_utc(user.otp_window_started_at)
        if user.otp_window_started_at is not None
        else None
    )
    if window_start is None or (now - window_start) >= timedelta(hours=1):
        user.otp_window_started_at = now
        user.otp_sent_count = 0
    if (user.otp_sent_count or 0) >= settings.otp_max_resends_per_hour:
        return generic_response

    user_id = user.id
    otp = _issue_otp(user, now)
    try:
        _send_verification_email(user, otp)
    except HTTPException:
        # Keep the previous OTP valid and do not distinguish this from any
        # other resend attempt in the public response.
        db.rollback()
        logger.warning("OTP resend email delivery failed for user id=%s", user_id)
        return generic_response
    db.commit()
    return generic_response


@router.post("/auth/login")
def login(body: LoginRequest, db: Session = Depends(get_db)):
    identifier = body.username.strip().lower()
    user = db.scalar(
        select(User).where(or_(User.username == identifier, User.email == identifier))
    )
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username or password.")
    if not user.is_verified:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail={
                "code": "EMAIL_NOT_VERIFIED",
                "message": "Please verify your email before signing in. Check your inbox for the verification code.",
            },
        )
    return {"token": create_access_token(user), "user": user_public(user)}


@router.get("/profile")
def get_profile(user: User = Depends(get_current_user)):
    return {"user": user_public(user)}


@router.put("/profile")
def update_profile(body: ProfileUpdateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.name is not None:
        user.name = body.name.strip()

    if body.dietary_preferences is not None:
        user.dietary_preferences = guardrails.normalize_dietary_preferences(
            body.dietary_preferences
        )
    if body.other_dietary_preference is not None:
        user.other_dietary_preference = body.other_dietary_preference.strip()

    preferences = guardrails.normalize_dietary_preferences(
        user.dietary_preferences or []
    )
    if body.food_preference is not None:
        food_pref = guardrails.normalize_diet(body.food_preference)
        if food_pref not in {"veg", "nonveg", "eggetarian", "vegan"}:
            raise HTTPException(422, "food_preference must be veg, nonveg, eggetarian or vegan.")
        user.food_preference = food_pref
        if body.diet is None:
            user.diet = "jain" if "jain" in preferences else food_pref

    if body.diet is not None:
        diet = body.diet.strip().lower()
        if diet not in guardrails.SUPPORTED_DIETS:
            raise HTTPException(422, "diet must be one of veg, jain, eggetarian, nonveg, vegan.")
        user.diet = diet
        if not user.food_preference or user.food_preference == "":
            user.food_preference = "veg" if diet == "jain" else diet
    elif body.food_preference is None and body.dietary_preferences is not None:
        base_food = (
            user.food_preference
            or ("veg" if user.diet == "jain" else user.diet)
        )
        if base_food not in {"veg", "nonveg", "eggetarian", "vegan"}:
            base_food = "veg"
        user.food_preference = base_food
        user.diet = "jain" if "jain" in preferences else base_food

    if body.allergens is not None:
        user.allergens = guardrails.normalize_allergens(body.allergens)
    if body.other_allergies is not None:
        user.other_allergies = body.other_allergies.strip()
    if body.city is not None:
        user.city = _canonical_city(body.city)
        lat, lng = CITY_CENTERS.get(user.city, (None, None))
        if lat is not None:
            user.lat, user.lng = lat, lng
    if body.area is not None:
        user.area = body.area.strip()
    if body.budget is not None:
        if body.budget < 0:
            raise HTTPException(422, "budget must be non-negative.")
        user.budget = float(body.budget)
    if body.address is not None:
        user.address = body.address.strip()

    if body.complete_onboarding:
        missing: list[str] = []
        if not user.city:
            missing.append("city")
        if not (user.area or "").strip():
            missing.append("area or locality")
        if user.food_preference not in {"veg", "nonveg", "eggetarian", "vegan"}:
            missing.append("food preference")
        if missing:
            raise HTTPException(
                422,
                detail={
                    "code": "ONBOARDING_INCOMPLETE",
                    "message": "Please complete: " + ", ".join(missing) + ".",
                },
            )
        user.onboarding_completed = True
    elif (
        body.food_preference is not None
        and body.area is not None
        and body.area.strip()
        and body.budget is not None
        and user.city
    ):
        user.onboarding_completed = True

    db.commit()
    db.refresh(user)
    return {"user": user_public(user)}


@router.post("/eval/token")
def eval_token(
    body: EvalTokenRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Create a fresh user with the supplied profile and return a bearer token usable with /mcp."""
    if not settings.eval_api_enabled:
        raise HTTPException(
            403,
            detail={
                "code": "EVAL_API_DISABLED",
                "message": "Evaluation token generation is disabled.",
            },
        )
    if settings.eval_internal_key:
        provided = request.headers.get("x-eval-key") or ""
        if not provided or not hmac.compare_digest(provided, settings.eval_internal_key):
            raise HTTPException(
                401,
                detail={
                    "code": "EVAL_UNAUTHORIZED",
                    "message": "A valid evaluation key is required.",
                },
            )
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
        is_verified=True,
        food_preference="veg" if diet == "jain" else diet,
        onboarding_completed=True,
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

    if not settings.gemini_api_key and not settings.groq_api_key:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "GEMINI_API_KEY_MISSING",
                "message": (
                    "GEMINI_API_KEY is not configured (GROQ_API_KEY fallback is "
                    "also unset). Add a key to the environment to use the Genie AI agent."
                ),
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
        "groq_configured": bool(settings.groq_api_key),
        "groq_model": settings.groq_model,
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
        "groq_configured": bool(settings.groq_api_key),
    }
