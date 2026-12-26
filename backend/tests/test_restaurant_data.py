"""Regression tests for restaurant category/name data and DB reseeding."""
from __future__ import annotations

from sqlalchemy import select

from app.models import Restaurant
from app.seed import load_restaurants, seed_database

NAME_PREFIX_CUISINE = {
    "Dosa": "South Indian",
    "Dragon": "Chinese",
    "Biryani": "Biryani",
    "Chaat": "Street Food",
    "Sweet": "Desserts",
    "Green": "Healthy",
    "Coastal": "Seafood",
    "Tadka": "North Indian",
    "Masala": "North Indian",
}


def test_dataset_has_no_name_prefix_cuisine_mismatches():
    rows = load_restaurants()
    mismatches = []
    for row in rows:
        prefix = row["name"].split()[0]
        expected = NAME_PREFIX_CUISINE.get(prefix)
        if expected is not None and expected != row["cuisine"]:
            mismatches.append((row["id"], row["name"], row["cuisine"]))
    assert mismatches == []
    r031 = next(r for r in rows if r["id"] == "R031")
    assert r031["name"] == "Sweet Express 31"
    assert r031["cuisine"] == "Desserts"


def test_seed_database_updates_existing_stale_restaurant_row(client, db):
    stale = db.get(Restaurant, "R031")
    assert stale is not None
    stale.name = "Biryani Express 31"
    db.commit()

    seed_database(db)
    db.expire_all()

    fixed = db.get(Restaurant, "R031")
    assert fixed.name == "Sweet Express 31"
    assert fixed.cuisine == "Desserts"

    bad = db.scalars(
        select(Restaurant).where(
            Restaurant.name.ilike("%Biryani Express%"),
            Restaurant.cuisine == "Desserts",
        )
    ).all()
    assert bad == []
