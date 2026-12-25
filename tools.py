"""The same typed registry serves Genie, REST and remote MCP clients."""

from commerce import *
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from typing import Annotated

hosts = ["localhost:*", "127.0.0.1:*", "[::1]:*"] + [
    h for h in os.getenv("PUBLIC_HOST", "").split(",") if h
]
mcp = FastMCP(
    "Twiggy",
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=hosts,
        allowed_origins=["https://" + h for h in hosts]
        + ["http://localhost:*", "http://127.0.0.1:*"],
    ),
)
Qty = Annotated[int, Field(ge=1, le=50)]


def current():
    with transaction() as db:
        return read(db, actor.get())


@mcp.tool()
def search_restaurants(
    query: str = "",
    cuisine: str = "",
    city: str = "",
    veg: bool = False,
    diet: Diet = "nonveg",
    max_price: int = 100000,
    min_rating: float = 0,
    max_eta: int = 1000,
    min_spice: int = 1,
    max_spice: int = 5,
    exclude_allergens: list[str] = [],
    restaurant_id: str = "",
) -> Search:
    """Search open local restaurants and matching safe dishes. Prices in INR per portion, ETA in minutes, restaurant rating 0–5, spice 1–5. Profile restrictions always apply."""
    p = current()["profile"]
    out = []
    excluded = set(map(normalize, exclude_allergens))
    for rid, r in R.items():
        if restaurant_id and rid != restaurant_id:
            continue
        if (
            r["city"] != p["city"]
            or city
            and city.title() != p["city"]
            or not r["is_open"]
            or r["rating"] < min_rating
            or cuisine.lower() not in r["cuisine"].lower()
        ):
            continue
        matches = []
        for d in menus[rid]:
            hay = (r["name"] + " " + r["cuisine"] + " " + d["name"]).lower()
            if not all(w in hay for w in query.lower().split()):
                continue
            if (
                d["price"] > max_price
                or not min_spice <= d["spice_level"] <= max_spice
                or veg
                and d["veg_type"] != "veg"
            ):
                continue
            if not safe(p, d) or not diet_ok(d, diet) or excluded & contains(d):
                continue
            item = lookup(p, d["id"])
            if item["eta"] <= max_eta:
                matches.append(item)
        if matches:
            out.append(
                Restaurant(**r, matches=sorted(matches, key=lambda d: -d["rating"]))
            )
    return Search(restaurants=sorted(out, key=lambda r: -r.rating))


@mcp.tool()
def get_menu(restaurant_id: str) -> Menu:
    """Show open restaurant menu filtered by profile. Use official IDs like R001."""
    p = current()["profile"]
    r = R.get(restaurant_id)
    check(
        r and r["is_open"] and r["city"] == p["city"],
        "Unknown, closed or outside delivery city",
    )
    return Menu(
        restaurant_id=restaurant_id,
        dishes=[lookup(p, d["id"]) for d in menus[restaurant_id] if safe(p, d)],
    )


def edit(*args):
    uid = actor.get()
    with transaction() as db:
        u = read(db, uid)
        result = change(u, *args)
        save(db, uid, u)
        return Cart(**result)


@mcp.tool()
def add_to_cart(dish_id: str, quantity: Qty = 1) -> Cart:
    """Add portions. A cart over budget needs separate approval before checkout."""
    return edit(dish_id, quantity)


@mcp.tool()
def update_cart(dish_id: str, quantity: int, replace_id: str | None = None) -> Cart:
    """Set quantity. Zero removes. For a swap, provide old replace_id and new dish_id."""
    return edit(dish_id, quantity, replace_id, False)


@mcp.tool()
def replace_cart(dish_id: str, expected_version: int, quantity: Qty = 1) -> Cart:
    """Only with explicit permission to replace the entire cart. Requires the version seen by the user."""
    uid = actor.get()
    with transaction() as db:
        u = read(db, uid)
        check(u["version"] == expected_version, "Cart or profile changed. Please search again.")
        u["cart"] = {}
        result = change(u, dish_id, quantity)
        save(db, uid, u)
        return Cart(**result)


@mcp.tool()
def view_cart() -> Cart:
    """Read your cart including totals and warnings."""
    return Cart(**cart(current()))


@mcp.tool()
def preview_order() -> Preview:
    """Display this exact cart and ask for explicit yes. If high_value or over_budget, use reconfirm_order after yes and ask again."""
    uid = actor.get()
    with transaction() as db:
        u = read(db, uid)
        c = cart(u)
        check(c["items"], "Cart is empty")
        t = key()
        expiry = time.time() + 300
        u["preview"] = dict(hash=digest(t), expires=expiry, cart=c, second=False)
        save(db, uid, u)
        return Preview(**c, confirmation_id=t, expires_at=expiry)


def validate(u, t):
    v = u["preview"]
    check(
        v
        and secrets.compare_digest(v["hash"], digest(t))
        and v["expires"] > time.time()
        and v["cart"] == cart(u),
        "Invalid or expired confirmation. Preview again.",
    )
    return v


@mcp.tool()
def reconfirm_order(confirmation_id: str) -> Preview:
    """After initial approval of over-budget or high-value cart, rotate ID. Show total and ask again before placing."""
    uid = actor.get()
    with transaction() as db:
        u = read(db, uid)
        v = validate(u, confirmation_id)
        check(
            not v["second"] and (v["cart"]["high_value"] or v["cart"]["over_budget"]),
            "Second preview unavailable",
        )
        t = key()
        v.update(hash=digest(t), second=True)
        save(db, uid, u)
        return Preview(**v["cart"], confirmation_id=t, expires_at=v["expires"])


@mcp.tool()
def place_order(confirmation_id: str) -> Order:
    """Only after explicit approval. Consumes a valid preview ID once."""
    uid = actor.get()
    with transaction() as db:
        u = read(db, uid)
        v = validate(u, confirmation_id)
        c = v["cart"]
        check(
            v["second"] or not (c["high_value"] or c["over_budget"]),
            "Additional confirmation required",
        )
        row = ("O" + secrets.token_hex(6), time.time(), json.dumps(c), 0)
        db.execute(
            "INSERT INTO orders(id,placed,receipt,cancelled,owner) VALUES(?,?,?,?,?)",
            (*row, uid),
        )
        db.execute("DELETE FROM invites WHERE owner=?", (uid,))
        u["cart"] = {}
        invalidate(u)
        save(db, uid, u)
        return Order(**receipt(row))


def find_order(order_id, cancel=False):
    uid = actor.get()
    with transaction() as db:
        row = db.execute(
            "SELECT id,placed,receipt,cancelled FROM orders WHERE owner=? AND id=?",
            (uid, order_id),
        ).fetchone()
        check(row, "Order unavailable")
        o = receipt(row)
        if cancel:
            check(o["status"] in states[:2], "Cancellation window closed")
            db.execute("UPDATE orders SET cancelled=1 WHERE id=?", (order_id,))
            o["status"] = "CANCELLED"
        return Order(**o)


@mcp.tool()
def track_order(order_id: str) -> Order:
    """Read live order status."""
    return find_order(order_id)


@mcp.tool()
def cancel_order(order_id: str) -> Order:
    """Cancel a placed or accepted order."""
    return find_order(order_id, True)


async def invoke(name, args):
    result = await mcp.call_tool(name, args)
    return result[1] if isinstance(result, tuple) else result
