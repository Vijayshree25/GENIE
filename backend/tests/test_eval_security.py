"""Security gates for the evaluation token endpoint."""
from __future__ import annotations

import pytest

from conftest import auth
from app.config import Settings, settings


def _payload():
    return {
        "diet": "veg",
        "allergens": [],
        "city": "Bengaluru",
        "budget": 500,
    }


def test_development_eval_behavior_unchanged(client, monkeypatch):
    monkeypatch.setattr(settings, "environment", "development")
    monkeypatch.setattr(settings, "eval_token_enabled", None)
    monkeypatch.setattr(settings, "eval_internal_key", None)

    res = client.post("/api/eval/token", json=_payload())
    assert res.status_code == 200
    token = res.json()["token"]
    profile = client.get("/api/profile", headers=auth(token))
    assert profile.status_code == 200
    assert profile.json()["user"]["is_eval"] is True


def test_production_access_denied_when_disabled(client, monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "eval_token_enabled", None)
    monkeypatch.setattr(settings, "eval_internal_key", "k" * 40)

    res = client.post("/api/eval/token", json=_payload())
    assert res.status_code == 403
    assert res.json()["detail"]["code"] == "EVAL_API_DISABLED"


def test_key_protection_rejects_unauthorized_requests(client, monkeypatch):
    monkeypatch.setattr(settings, "environment", "development")
    monkeypatch.setattr(settings, "eval_token_enabled", True)
    monkeypatch.setattr(settings, "eval_internal_key", "k" * 40)

    missing = client.post("/api/eval/token", json=_payload())
    assert missing.status_code == 401
    assert missing.json()["detail"]["code"] == "EVAL_UNAUTHORIZED"

    wrong = client.post(
        "/api/eval/token", json=_payload(), headers={"X-Eval-Key": "wrong-key"}
    )
    assert wrong.status_code == 401

    allowed = client.post(
        "/api/eval/token", json=_payload(), headers={"X-Eval-Key": "k" * 40}
    )
    assert allowed.status_code == 200
    assert allowed.json()["token"]


def test_authorized_production_eval_requests_work(client, monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "eval_token_enabled", True)
    monkeypatch.setattr(settings, "eval_internal_key", "k" * 40)

    res = client.post(
        "/api/eval/token", json=_payload(), headers={"X-Eval-Key": "k" * 40}
    )
    assert res.status_code == 200
    token = res.json()["token"]
    assert client.get("/api/profile", headers=auth(token)).status_code == 200


def test_production_eval_enabled_requires_strong_key():
    weak = Settings(
        environment="production",
        jwt_secret="x" * 48,
        eval_token_enabled=True,
        eval_internal_key=None,
    )
    with pytest.raises(RuntimeError, match="EVAL_INTERNAL_KEY"):
        weak.validate_production_secrets()

    short = Settings(
        environment="production",
        jwt_secret="x" * 48,
        eval_token_enabled=True,
        eval_internal_key="short",
    )
    with pytest.raises(RuntimeError, match="EVAL_INTERNAL_KEY"):
        short.validate_production_secrets()

    disabled = Settings(
        environment="production",
        jwt_secret="x" * 48,
        eval_token_enabled=None,
        eval_internal_key=None,
    )
    disabled.validate_production_secrets()

    authorized = Settings(
        environment="production",
        jwt_secret="x" * 48,
        eval_token_enabled=True,
        eval_internal_key="k" * 40,
    )
    authorized.validate_production_secrets()
