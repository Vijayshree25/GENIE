"""Pydantic request schemas for the REST API."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class RegisterRequest(BaseModel):
    username: str | None = Field(default=None, max_length=40)
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    name: str = ""
    diet: str = "nonveg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: float = 500
    address: str = ""

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        email = value.strip().lower()
        if "@" not in email or "." not in email.split("@")[-1] or " " in email:
            raise ValueError("Enter a valid email address.")
        return email


class LoginRequest(BaseModel):
    username: str
    password: str


class VerifyOtpRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    otp: str = Field(min_length=6, max_length=6)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class ResendOtpRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class ProfileUpdateRequest(BaseModel):
    name: str | None = None
    diet: str | None = None
    food_preference: str | None = None
    allergens: list[str] | None = None
    other_allergies: str | None = None
    dietary_preferences: list[str] | None = None
    other_dietary_preference: str | None = None
    city: str | None = None
    area: str | None = None
    budget: float | None = None
    address: str | None = None
    complete_onboarding: bool = False


class EvalTokenRequest(BaseModel):
    diet: str = "nonveg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: float | None = None


class CartAddRequest(BaseModel):
    dish_id: str
    quantity: int = 1
    mode: Literal["add", "set", "remove"] = "add"
    restaurant_id: str | None = None
    replace_cart: bool = False


class CartUpdateRequest(BaseModel):
    quantity: int


class PreviewRequest(BaseModel):
    confirmed_over_budget: bool = False


class PlaceOrderRequest(BaseModel):
    confirmation_id: str


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    history: list[dict[str, str]] = Field(default_factory=list)
    confirmation_id: str | None = None
    confirm_order: bool = False
