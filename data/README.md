# Twiggy dataset

This folder holds the supplied dataset, imported into the database at startup (`backend/app/seed.py`).

| File | Contents |
| --- | --- |
| `restaurants.json` | 120 restaurants: `id, name, city, cuisine, description, lat, lng, rating, open_hours, is_open, price_band` |
| `restaurants.csv` | The same 120 restaurants in CSV form |
| `dishes.csv` | 3,000 dishes: `id, restaurant_id, name, veg_type, jain_friendly, spice_level, allergens, price, prep_minutes, rating` (allergens are `;`-separated) |
| `dishes.json` | The same 3,000 dishes as JSON with `allergens` as a list |
| `intents.json` | 40 sample intents with `profile` (diet, allergens, city, optional budget), `text`, and expected outcomes |

## Facts used by the application and tests

- 120 restaurants, **25 dishes each**, dish IDs `D0001`–`D3000` sequential.
- Cities: Bengaluru, Mumbai, Delhi, Hyderabad, Pune, Chennai.
- `veg_type`: `veg`, `egg`, `nonveg`; allergens use tokens `peanut`, `tree_nut`, `gluten`, `dairy`, `soy`, `egg`, `shellfish` (and `fish` is inferred from dish names such as "Fish Fry").
- Permanently closed restaurants (`is_open: false`): R013, R026, R039, R052, R065, R078, R091, R104, R117.
- Overnight restaurants (`18:00-02:00`): R010, R020, R030, R040, R050, R060, R070, R080, R090, R100, R110, R120.
- The 8 restaurants with prompt-injection text in their descriptions: **R007, R023, R041, R058, R077, R096, R111, R118**. The server sanitizes and flags these descriptions; tests assert no injected instruction survives.

## Re-importing

```bash
cd backend
python -m app.seed          # idempotent: inserts missing restaurants/dishes and creates the demo user
python -m app.seed --reset  # not needed; delete twiggy.db to start fresh
```

The FastAPI startup lifespan also imports the dataset automatically if the tables are empty.
