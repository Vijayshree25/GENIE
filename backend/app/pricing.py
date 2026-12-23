"""Server-side pricing and deterministic ETA calculation."""
from __future__ import annotations

import math
from typing import Iterable

from .models import Dish, Restaurant, User

GST_RATE = 0.05
DELIVERY_FEE = 30.0
FREE_DELIVERY_THRESHOLD = 500.0
DISCOUNT_THRESHOLD = 750.0
DISCOUNT_RATE = 0.10
MAX_DISCOUNT = 100.0
AVG_SPEED_KMH = 22.0
MIN_TRAVEL_MINUTES = 5

# City centres used for deterministic delivery distance when a user has no lat/lng.
CITY_CENTERS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Pune": (18.5204, 73.8567),
    "Chennai": (13.0827, 80.2707),
}


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    radius = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlambda / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


def travel_minutes(distance_km: float) -> int:
    minutes = math.ceil(distance_km / AVG_SPEED_KMH * 60)
    return max(MIN_TRAVEL_MINUTES, minutes)


def user_coordinates(user: User) -> tuple[float, float]:
    if user.lat is not None and user.lng is not None:
        return float(user.lat), float(user.lng)
    return CITY_CENTERS.get(user.city, CITY_CENTERS["Bengaluru"])


def delivery_distance_km(user: User, restaurant: Restaurant) -> float:
    lat, lng = user_coordinates(user)
    return round(haversine_km(lat, lng, restaurant.lat, restaurant.lng), 2)


def estimate_eta_minutes(user: User, restaurant: Restaurant, dishes: Iterable[Dish]) -> int:
    """ETA = longest dish preparation time + distance-based travel time (never random)."""
    prep = max((d.prep_minutes for d in dishes), default=0)
    travel = travel_minutes(delivery_distance_km(user, restaurant))
    return int(prep + travel)


def compute_totals(priced_items: Iterable[tuple[int, float]]) -> dict:
    """priced_items: iterable of (quantity, unit_price). All money is server-calculated."""
    subtotal = round(sum(qty * price for qty, price in priced_items), 2)
    tax = round(subtotal * GST_RATE, 2)
    delivery_fee = 0.0 if subtotal >= FREE_DELIVERY_THRESHOLD or subtotal == 0 else DELIVERY_FEE
    discount = round(min(MAX_DISCOUNT, subtotal * DISCOUNT_RATE), 2) if subtotal >= DISCOUNT_THRESHOLD else 0.0
    total = round(subtotal + tax + delivery_fee - discount, 2)
    return {
        "subtotal": subtotal,
        "tax": tax,
        "delivery_fee": delivery_fee,
        "discount": discount,
        "total": total,
    }
