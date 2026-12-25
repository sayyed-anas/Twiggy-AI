"""Immutable official catalogue and transactional per-user commerce state."""

import json, math, os, sqlite3, time, secrets, hashlib, re
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Literal
from pathlib import Path
from pydantic import BaseModel, Field, model_validator


def load(name):
    return {x["id"]: x for x in json.loads(Path(f"data/{name}.json").read_text())}


R, D = load("restaurants"), load("dishes")
centers = {
    "Bengaluru": (12.968, 77.5871),
    "Chennai": (13.0689, 80.2747),
    "Delhi": (28.6225, 77.2146),
    "Hyderabad": (17.3892, 78.4804),
    "Mumbai": (19.059, 72.8782),
    "Pune": (18.5116, 73.8745),
}
menus = {rid: [d for d in D.values() if d["restaurant_id"] == rid] for rid in R}
allergens = {a for d in D.values() for a in d["allergens"]}
actor = ContextVar("actor")
DB = os.getenv("DB", "twiggy.db")
EVALUATION = os.getenv("TWIGGY_EVAL") == "1"
if EVALUATION:
    DB += ".eval.db"
elif os.getenv("OTP_DEMO") == "1":
    DB += ".demo.db"
states = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def key():
    return secrets.token_urlsafe(32)


def digest(t):
    return hashlib.sha256(t.encode()).hexdigest()


def check(condition, message):
    if not condition:
        raise ValueError(message)


@contextmanager
def transaction():
    db = sqlite3.connect(DB, timeout=10)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield db
    finally:
        db.close()


def init():
    with transaction() as db:
        db.executescript("""
  CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,email TEXT UNIQUE,password TEXT,state TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS sessions_v2(hash TEXT PRIMARY KEY,owner TEXT,expires REAL,scope TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS challenges(id TEXT PRIMARY KEY,email TEXT UNIQUE,proof BLOB,expires REAL,attempts INTEGER,payload TEXT);
  CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY,owner TEXT,placed REAL,receipt TEXT,cancelled INTEGER DEFAULT 0);
  CREATE INDEX IF NOT EXISTS history ON orders(owner,placed);
  CREATE TABLE IF NOT EXISTS invites(hash TEXT PRIMARY KEY,owner TEXT UNIQUE,expires REAL);
  CREATE TABLE IF NOT EXISTS simulator_meta(name TEXT PRIMARY KEY);
  """)
        # Preserve progress from the fixed-step simulator once per database.
        db.execute("BEGIN IMMEDIATE")
        if db.execute("INSERT OR IGNORE INTO simulator_meta VALUES ('eta_v1')").rowcount:
            now = time.time()
            legacy_step = max(1, int(os.getenv("STEP_SECONDS") or "20"))
            rows = db.execute("SELECT id,placed,receipt FROM orders WHERE cancelled=0").fetchall()
            for oid, placed, body in rows:
                stage = min(4, int((now - placed) / legacy_step))
                if stage > 0:
                    data = json.loads(body)
                    data["_minimum_stage"] = stage
                    db.execute("UPDATE orders SET receipt=? WHERE id=?", (json.dumps(data), oid))


def read(db, uid):
    return json.loads(
        db.execute("SELECT state FROM users WHERE id=?", (uid,)).fetchone()[0]
    )


def save(db, uid, u):
    db.execute("UPDATE users SET state=? WHERE id=?", (json.dumps(u), uid))


def normalize(a):
    a = a.strip().lower().replace(" ", "_").replace("-", "_").rstrip("s")
    a = {
        "milk": "dairy",
        "groundnut": "peanut",
        "soya": "soy",
        "treenut": "tree_nut",
        "prawn": "shellfish",
    }.get(a, a)
    check(
        a in allergens,
        "Unsupported allergen. Choose from " + ", ".join(sorted(allergens)),
    )
    return a


Diet = Literal["veg", "jain", "eggetarian", "nonveg"]


class Profile(BaseModel):
    city: str = "Bengaluru"
    address: str = Field(default="City centre", min_length=1, max_length=200)
    diet: Diet = "veg"
    allergens: list[str] = []
    budget: int = Field(default=500, gt=0, le=100000)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)

    @model_validator(mode="after")
    def validate_profile(self):
        self.city = self.city.strip().title().replace("Bangalore", "Bengaluru")
        check(self.city in centers, "Choose a supported city")
        check((self.lat is None) == (self.lng is None), "Provide both coordinates")
        self.allergens = sorted(set(map(normalize, self.allergens)))
        return self


def eta(p, r, d):
    x, y = centers[p["city"]] if p["lat"] is None else (p["lat"], p["lng"])
    a, b, c, e = map(math.radians, [x, y, r["lat"], r["lng"]])
    km = 12742 * math.asin(
        min(
            1,
            math.sqrt(
                math.sin((a - c) / 2) ** 2
                + math.cos(a) * math.cos(c) * math.sin((b - e) / 2) ** 2
            ),
        )
    )
    return d["prep_minutes"] + math.ceil(km * 60 / 25)


def diet_ok(d, diet):
    return (
        diet == "nonveg"
        or (diet == "eggetarian" and d["veg_type"] != "nonveg")
        or (d["veg_type"] == "veg" and (diet != "jain" or d["jain_friendly"]))
    )


def contains(d):
    tags = set(d["allergens"])
    for pattern, a in [
        ("prawn|crab", "shellfish"),
        ("paneer|butter|rasmalai", "dairy"),
        ("peanut", "peanut"),
        ("egg", "egg"),
    ]:
        if re.search(pattern, d["name"], re.I):
            tags.add(a)
    return tags


def safe(p, d):
    return diet_ok(d, p["diet"]) and not contains(d).intersection(p["allergens"])


def lookup(p, did):
    check(did in D, "Unknown dish")
    d = D[did]
    r = R[d["restaurant_id"]]
    check(r["city"] == p["city"], "Outside delivery city")
    check(r["is_open"], "Restaurant is closed")
    check(safe(p, d), "Dish conflicts with diet or allergens")
    return {
        **d,
        "allergens": sorted(contains(d)),
        "restaurant": r["name"],
        "eta": eta(p, r, d),
    }


class Dish(BaseModel):
    id: str
    restaurant_id: str
    restaurant: str
    name: str
    price: int
    rating: float
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    prep_minutes: int
    eta: int


class Item(Dish):
    quantity: int


class Cart(BaseModel):
    items: list[Item]
    total: int
    eta: int
    over_budget: bool
    high_value: bool
    version: int


class Preview(Cart):
    confirmation_id: str
    expires_at: float


class Order(Cart):
    order_id: str
    status: str
    placed_at: float


class Restaurant(BaseModel):
    id: str
    name: str
    cuisine: str
    city: str
    rating: float
    is_open: bool
    matches: list[Dish]


class Search(BaseModel):
    restaurants: list[Restaurant]


class Menu(BaseModel):
    restaurant_id: str
    dishes: list[Dish]


def cart(u):
    p = u["profile"]
    items = [dict(lookup(p, k), quantity=v) for k, v in u["cart"].items()]
    total = sum(i["price"] * i["quantity"] for i in items)
    return dict(
        items=items,
        total=total,
        eta=max((i["eta"] for i in items), default=0),
        over_budget=total > p["budget"],
        high_value=total > 2000,
        version=u["version"],
    )


def invalidate(u):
    u.update(version=u["version"] + 1, preview=None)


def change(u, dish_id, quantity, replace_id=None, add=True):
    check(0 <= quantity <= 50, "Quantity must be 0–50")
    c = u["cart"]
    if replace_id is not None:
        check(replace_id in c, "Item missing")
        del c[replace_id]
    if quantity:
        c[dish_id] = (c.get(dish_id, 0) if add else 0) + quantity
    else:
        check(dish_id in c, "Item missing")
        del c[dish_id]
    check(sum(c.values()) <= 50, "Cart limit is 50 portions")
    invalidate(u)
    return cart(u)


def stage_offsets(eta_minutes):
    """Seconds after checkout. A 30-minute trip changes at 2, 5, 20 and 30 min."""
    minutes = max(1, int(eta_minutes))
    return (0, 4 * minutes, 10 * minutes, 40 * minutes, 60 * minutes)


def receipt(row):
    oid, when, body, cancelled = row
    data = json.loads(body)
    minimum = data.pop("_minimum_stage", 0)
    if cancelled:
        status = "CANCELLED"
    else:
        now = time.time()
        # Use the saved ETA so a restart or a profile edit cannot reset the clock.
        offsets = stage_offsets(data["eta"])
        stage = sum(now >= when + offset for offset in offsets[1:])
        status = states[max(minimum, stage)]
    return dict(data, order_id=oid, placed_at=when, status=status)


def history(db, uid):
    return [
        receipt(r)
        for r in db.execute(
            "SELECT id,placed,receipt,cancelled FROM orders WHERE owner=? ORDER BY placed DESC LIMIT 20",
            (uid,),
        )
    ]
