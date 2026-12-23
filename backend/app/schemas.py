"""Pydantic request schemas for the REST API."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=40)
    password: str = Field(min_length=6, max_length=128)
    name: str = ""
    diet: str = "nonveg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: float = 500
    address: str = ""


class LoginRequest(BaseModel):
    username: str
    password: str


class ProfileUpdateRequest(BaseModel):
    name: str | None = None
    diet: str | None = None
    allergens: list[str] | None = None
    city: str | None = None
    budget: float | None = None
    address: str | None = None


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
