"""Email OTP verification: registration, verify, expiry, reuse, resend, limits."""
from __future__ import annotations

import uuid
from datetime import timedelta

from conftest import FIXED_NOW
from sqlalchemy import select

from app import email_service
from app.clock import set_now_override
from app.config import settings
from app.database import SessionLocal
from app.models import User


def _register(client, monkeypatch, *, diet="veg", city="Bengaluru"):
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(
        email_service,
        "send_otp_email",
        lambda to_email, otp, name="": sent.append((to_email, otp)),
    )
    name = f"otp_{uuid.uuid4().hex[:8]}"
    email = f"{name}@example.com"
    res = client.post(
        "/api/auth/register",
        json={
            "username": name,
            "email": email,
            "password": "secret12345",
            "city": city,
            "diet": diet,
            "allergens": [],
            "budget": 500,
        },
    )
    assert res.status_code == 201, res.text
    return {"username": name, "email": email, "password": "secret12345", "sent": sent}


def _db_user(email: str) -> User:
    db = SessionLocal()
    try:
        return db.scalar(select(User).where(User.email == email))
    finally:
        db.close()


def test_register_creates_unverified_account_and_stores_only_otp_hash(client, monkeypatch):
    reg = _register(client, monkeypatch)
    user = _db_user(reg["email"])
    otp = reg["sent"][-1][1]

    assert user is not None
    assert user.is_verified is False
    assert user.otp_hash and user.otp_hash != otp
    assert len(otp) == 6 and otp.isdigit()
    assert user.otp_expires_at is not None

    # Unverified login must be rejected with a clear message.
    login = client.post(
        "/api/auth/login",
        json={"username": reg["username"], "password": reg["password"]},
    )
    assert login.status_code == 403
    detail = login.json()["detail"]
    assert detail["code"] == "EMAIL_NOT_VERIFIED"
    assert "verify your email" in detail["message"].lower()

    # Valid OTP verifies the account and cannot be reused.
    verify = client.post(
        "/api/auth/verify-otp", json={"email": reg["email"], "otp": otp}
    )
    assert verify.status_code == 200
    verified_user = _db_user(reg["email"])
    assert verified_user.is_verified is True
    assert verified_user.otp_hash is None
    assert verified_user.otp_expires_at is None

    reuse = client.post(
        "/api/auth/verify-otp", json={"email": reg["email"], "otp": otp}
    )
    assert reuse.status_code == 400
    assert "already verified" in reuse.json()["detail"].lower()

    login_ok = client.post(
        "/api/auth/login",
        json={"username": reg["username"], "password": reg["password"]},
    )
    assert login_ok.status_code == 200
    assert login_ok.json()["token"]


def test_invalid_otp_counts_attempts_and_locks_after_limit(client, monkeypatch):
    reg = _register(client, monkeypatch)
    real_otp = reg["sent"][-1][1]
    wrong = "000000" if real_otp != "000000" else "111111"

    for attempt in range(1, settings.otp_max_attempts):
        res = client.post(
            "/api/auth/verify-otp", json={"email": reg["email"], "otp": wrong}
        )
        assert res.status_code == 400, res.text
        user = _db_user(reg["email"])
        assert user.otp_attempts == attempt

    final = client.post(
        "/api/auth/verify-otp", json={"email": reg["email"], "otp": wrong}
    )
    assert final.status_code == 400
    assert "too many incorrect attempts" in str(final.json()["detail"]).lower()

    # Even the real OTP is now invalid until a resend is requested.
    after_lock = client.post(
        "/api/auth/verify-otp", json={"email": reg["email"], "otp": real_otp}
    )
    assert after_lock.status_code == 400
    assert _db_user(reg["email"]).is_verified is False


def test_expired_otp_is_rejected(client, monkeypatch):
    reg = _register(client, monkeypatch)
    otp = reg["sent"][-1][1]

    set_now_override(FIXED_NOW + timedelta(minutes=settings.otp_expiry_minutes + 1))
    res = client.post(
        "/api/auth/verify-otp", json={"email": reg["email"], "otp": otp}
    )
    assert res.status_code == 400
    assert "expired" in str(res.json()["detail"]).lower()
    assert _db_user(reg["email"]).is_verified is False


def test_resend_enforces_cooldown_and_invalidates_previous_otp(client, monkeypatch):
    reg = _register(client, monkeypatch)
    old_otp = reg["sent"][-1][1]
    sent_before = len(reg["sent"])

    # Immediate resend is throttled internally but returns the generic response.
    early = client.post("/api/auth/resend-otp", json={"email": reg["email"]})
    assert early.status_code == 200
    assert early.json()["success"] is True
    assert len(reg["sent"]) == sent_before  # no new email was sent

    set_now_override(FIXED_NOW + timedelta(seconds=settings.otp_resend_cooldown_seconds + 1))
    resent = client.post("/api/auth/resend-otp", json={"email": reg["email"]})
    assert resent.status_code == 200
    assert len(reg["sent"]) == sent_before + 1
    new_otp = reg["sent"][-1][1]
    assert new_otp != old_otp

    # The previous OTP is invalidated by the resend.
    old_result = client.post(
        "/api/auth/verify-otp", json={"email": reg["email"], "otp": old_otp}
    )
    assert old_result.status_code == 400

    ok = client.post(
        "/api/auth/verify-otp", json={"email": reg["email"], "otp": new_otp}
    )
    assert ok.status_code == 200
    assert _db_user(reg["email"]).is_verified is True


def test_resend_rate_limit_per_hour(client, monkeypatch):
    reg = _register(client, monkeypatch)
    # Registration already used 1 of settings.otp_max_resends_per_hour sends.
    now = FIXED_NOW
    for _ in range(settings.otp_max_resends_per_hour - 1):
        now = now + timedelta(seconds=settings.otp_resend_cooldown_seconds + 1)
        set_now_override(now)
        res = client.post("/api/auth/resend-otp", json={"email": reg["email"]})
        assert res.status_code == 200, res.text

    sent_at_limit = len(reg["sent"])
    now = now + timedelta(seconds=settings.otp_resend_cooldown_seconds + 1)
    set_now_override(now)
    blocked = client.post("/api/auth/resend-otp", json={"email": reg["email"]})
    assert blocked.status_code == 200
    assert blocked.json()["success"] is True
    # Hourly limit is still enforced internally: no email was sent.
    assert len(reg["sent"]) == sent_at_limit


def test_smtp_failure_rolls_back_pending_registration(client, monkeypatch):
    def fail(*args, **kwargs):
        raise email_service.EmailDeliveryError("smtp down")

    monkeypatch.setattr(email_service, "send_otp_email", fail)
    email = f"fail_{uuid.uuid4().hex[:8]}@example.com"
    res = client.post(
        "/api/auth/register",
        json={
            "username": f"fail_{uuid.uuid4().hex[:8]}",
            "email": email,
            "password": "strongpass123",
            "city": "Bengaluru",
        },
    )
    assert res.status_code == 503
    assert res.json()["detail"]["code"] == "EMAIL_DELIVERY_FAILED"
    assert _db_user(email) is None


def test_resend_smtp_failure_preserves_previous_otp(client, monkeypatch):
    reg = _register(client, monkeypatch)
    old_otp = reg["sent"][-1][1]

    set_now_override(FIXED_NOW + timedelta(seconds=settings.otp_resend_cooldown_seconds + 1))

    def fail(*args, **kwargs):
        raise email_service.EmailDeliveryError("smtp down")

    monkeypatch.setattr(email_service, "send_otp_email", fail)
    res = client.post("/api/auth/resend-otp", json={"email": reg["email"]})
    # Delivery failure does not expose account state and does not break the old OTP.
    assert res.status_code == 200
    assert res.json()["success"] is True
    ok = client.post(
        "/api/auth/verify-otp", json={"email": reg["email"], "otp": old_otp}
    )
    assert ok.status_code == 200


def test_resend_returns_identical_response_for_unknown_verified_and_unverified(client, monkeypatch):
    verified = _register(client, monkeypatch)
    verified_otp = verified["sent"][-1][1]
    assert client.post(
        "/api/auth/verify-otp", json={"email": verified["email"], "otp": verified_otp}
    ).status_code == 200

    pending = _register(client, monkeypatch)
    sent_before = len(pending["sent"])

    unknown = client.post(
        "/api/auth/resend-otp",
        json={"email": f"unknown_{uuid.uuid4().hex[:8]}@example.com"},
    )
    verified_res = client.post(
        "/api/auth/resend-otp", json={"email": verified["email"]}
    )
    assert unknown.status_code == 200
    assert verified_res.status_code == 200
    # No OTP emails are sent to unknown or already verified addresses.
    assert len(pending["sent"]) == sent_before

    set_now_override(FIXED_NOW + timedelta(seconds=settings.otp_resend_cooldown_seconds + 1))
    eligible = client.post(
        "/api/auth/resend-otp", json={"email": pending["email"]}
    )
    assert eligible.status_code == 200
    assert len(pending["sent"]) == sent_before + 1  # eligible account got a new code

    assert unknown.json() == verified_res.json() == eligible.json()
    assert set(unknown.json()) == {
        "success",
        "message",
        "expires_in_seconds",
        "resend_after_seconds",
    }


def test_duplicate_email_registration_is_indistinguishable(client, monkeypatch):
    reg = _register(client, monkeypatch)
    before = len(reg["sent"])
    dup = client.post(
        "/api/auth/register",
        json={
            "username": f"another_{uuid.uuid4().hex[:8]}",
            "email": reg["email"],
            "password": reg["password"],
            "city": "Pune",
        },
    )
    assert dup.status_code == 201
    assert dup.json()["requires_verification"] is True
    assert dup.json()["email"] == reg["email"]
    assert "user" not in dup.json()
    assert len(reg["sent"]) == before  # no extra OTP email sent
    # The existing account was not overwritten.
    assert _db_user(reg["email"]).username == reg["username"]


def test_unverified_user_cannot_be_issued_a_jwt(client, monkeypatch):
    from app.security import create_access_token

    reg = _register(client, monkeypatch)
    user = _db_user(reg["email"])
    try:
        create_access_token(user)
    except ValueError as exc:
        assert "unverified" in str(exc).lower()
    else:
        raise AssertionError("an unverified user must never receive a JWT")


def test_production_configuration_rejects_weak_secrets():
    from app.config import DEFAULT_JWT_SECRET, Settings

    weak = Settings(environment="production", jwt_secret=DEFAULT_JWT_SECRET)
    try:
        weak.validate_production_secrets()
    except RuntimeError as exc:
        assert "JWT_SECRET" in str(exc)
    else:
        raise AssertionError("default JWT_SECRET must be rejected in production")

    strong = Settings(
        environment="production", jwt_secret="x" * 48, otp_hmac_secret="y" * 48
    )
    strong.validate_production_secrets()

    weak_otp = Settings(
        environment="production", jwt_secret="x" * 48, otp_hmac_secret="short"
    )
    try:
        weak_otp.validate_production_secrets()
    except RuntimeError as exc:
        assert "OTP_HMAC_SECRET" in str(exc)
    else:
        raise AssertionError("short OTP_HMAC_SECRET must be rejected in production")
