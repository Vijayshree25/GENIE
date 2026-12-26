"""Import the supplied dataset (120 restaurants, 3000 dishes) into the database."""
from __future__ import annotations

import csv
import json
import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import DATA_DIR
from .database import SessionLocal, init_db
from .models import Dish, Restaurant, User

logger = logging.getLogger("twiggy.seed")


def load_restaurants() -> list[dict]:
    with open(DATA_DIR / "restaurants.json", encoding="utf-8") as fh:
        return json.load(fh)


def load_dishes() -> list[dict]:
    dishes: list[dict] = []
    with open(DATA_DIR / "dishes.csv", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            dishes.append(
                {
                    "id": row["id"],
                    "restaurant_id": row["restaurant_id"],
                    "name": row["name"],
                    "veg_type": row["veg_type"],
                    "jain_friendly": row["jain_friendly"].strip().lower() in ("true", "1", "yes"),
                    "spice_level": int(row["spice_level"]),
                    "allergens": [a for a in row["allergens"].split(";") if a],
                    "price": int(row["price"]),
                    "prep_minutes": int(row["prep_minutes"]),
                    "rating": float(row["rating"]),
                }
            )
    return dishes


def seed_database(session: Session) -> dict:
    """Idempotently import the full supplied dataset."""
    restaurants = load_restaurants()
    dishes = load_dishes()

    # Keep existing rows aligned with the dataset (e.g. corrected restaurant
    # names/categories) instead of only inserting missing ones.
    restaurant_fields = (
        "name", "city", "cuisine", "description", "lat", "lng",
        "rating", "open_hours", "is_open", "price_band",
    )
    existing = {row.id: row for row in session.scalars(select(Restaurant))}
    for data in restaurants:
        row = existing.get(data["id"])
        if row is None:
            session.add(Restaurant(**data))
        else:
            for field in restaurant_fields:
                if field in data:
                    setattr(row, field, data[field])
    session.flush()

    existing_dishes = session.scalar(select(func.count()).select_from(Dish)) or 0
    if existing_dishes != len(dishes):
        existing_ids = set(session.scalars(select(Dish.id)))
        for d in dishes:
            if d["id"] not in existing_ids:
                session.add(Dish(**d))
        session.flush()
    session.commit()

    restaurant_count = session.scalar(select(func.count()).select_from(Restaurant))
    dish_count = session.scalar(select(func.count()).select_from(Dish))
    logger.info("Dataset ready: %s restaurants, %s dishes", restaurant_count, dish_count)
    return {"restaurants": restaurant_count, "dishes": dish_count}


def ensure_demo_user(session: Session) -> User:
    """A stable demo account for local walkthroughs."""
    from .security import hash_password

    user = session.scalar(select(User).where(User.username == "demo"))
    if user is None:
        user = User(
            username="demo",
            password_hash=hash_password("demo1234"),
            name="Demo Foodie",
            diet="nonveg",
            allergens=[],
            city="Bengaluru",
            budget=500,
            address="MG Road, Bengaluru",
            lat=12.9716,
            lng=77.5946,
            is_verified=True,
            food_preference="nonveg",
            onboarding_completed=True,
        )
        session.add(user)
        session.commit()
    else:
        changed = False
        if not user.is_verified:
            user.is_verified = True
            changed = True
        if not user.onboarding_completed:
            user.onboarding_completed = True
            changed = True
        if changed:
            session.commit()
    return user


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    init_db()
    db = SessionLocal()
    try:
        print(seed_database(db))
        ensure_demo_user(db)
    finally:
        db.close()
