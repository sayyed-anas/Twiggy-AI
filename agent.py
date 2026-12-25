"""Deterministic checkout state machine, local language rules and optional LLM search planning."""

from tools import invoke, current
from commerce import *
from datetime import datetime, timezone, timedelta
import httpx
from collections import Counter


def daypart():
    h = datetime.now(timezone(timedelta(hours=5, minutes=30))).hour
    return (
        "breakfast"
        if 5 <= h < 11
        else "lunch" if 11 <= h < 16 else "snack" if 16 <= h < 19 else "dinner"
    )


async def interpret(text):
    # Optional model has a single read-only planning tool and no access to the catalogue or approval state.
    if not os.getenv("GROQ_API_KEY"):
        return {}
    schema = {
        "type": "function",
        "function": {
            "name": "find_food",
            "description": "Extract dish keywords in English, optional spice preference and quantity from the user's request. Translate Hinglish. Return empty query if vague.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "quantity": {"type": "integer"},
                    "spicy": {"type": "boolean"},
                },
                "required": ["query"],
            },
        },
    }
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            res = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": "Bearer " + os.environ["GROQ_API_KEY"]},
                json={
                    "model": os.environ["GROQ_MODEL"],
                    "messages": [{"role": "user", "content": text}],
                    "tools": [schema],
                    "tool_choice": "required",
                    "temperature": 0,
                },
            )
            a = json.loads(
                res.json()["choices"][0]["message"]["tool_calls"][0]["function"][
                    "arguments"
                ]
            )
            if (
                isinstance(a, dict)
                and isinstance(a.get("query"), str)
                and type(a.get("quantity", 1)) == int
            ):
                return a
    except (KeyError, IndexError, ValueError, TypeError, httpx.HTTPError):
        pass
    return {}


def filters(t):
    f = {}
    money = re.search(
        r"(?:under|below|within|budget|upto|up to|less than|max|andar)\s*₹?\s*(\d+)|₹?\s*(\d+)\s*(?:ke andar|se kam|rupees|rs\b)",
        t,
    )
    if money:
        f["max_price"] = int(money[1] or money[2]) - int(
            money[0].startswith(("under", "below", "less")) or "se kam" in money[0]
        )
    eta = re.search(r"(\d+)\s*(?:min|minute)", t)
    if eta:
        f["max_eta"] = int(eta[1])
    rating = re.search(
        r"(\d(?:\.\d)?)\s*(?:star|rating)|(?:rating|rated)\s*(?:above|over|at least)?\s*(\d(?:\.\d)?)",
        t,
    )
    if rating:
        f["min_rating"] = float(rating[1] or rating[2])
    if re.search("mild|less spicy|not spicy|kam teekha|no spice|low spice", t):
        f["max_spice"] = 2
    elif re.search("spicy|teekha|tikha|teekhi", t):
        f["min_spice"] = 4
    if "jain" in t:
        f["diet"] = "jain"
    elif re.search(r"\b(veg|vegetarian|shakahari)\b", t) and not re.search(
        "non[ -]?veg", t
    ):
        f["veg"] = True
    avoided = []
    for a in [*allergens, "milk", "groundnut", "soya", "tree nut"]:
        if re.search(
            r"(?:no|without|avoid|allerg\w*|exclude|bina)\b.{0,36}\b"
            + a
            + r"s?\b|\b"
            + a
            + r"s?[- ]+(?:free|nahi|mat|allergy)",
            t,
        ):
            avoided.append(normalize(a))
    if avoided:
        f["exclude_allergens"] = avoided
    return f


async def respond(raw, s, emit):
    t = raw.lower().strip(" .!?").replace("biryanis", "biryani")
    t = re.sub(
        r"\b(ek|teen|chaar)\b",
        lambda m: {"ek": "one", "teen": "three", "chaar": "four"}[m[0]],
        t,
    )
    t = re.sub(r"\bdo (?=paneer|dosa|biryani|idli|chicken)", "two ", t)
    t = re.sub(r"\b(bhej|mangwa|kar) do\b", "order", t)
    p = current()["profile"]

    async def call(name, **args):
        await emit("tool", name)
        return await invoke(name, args)

    async def preview(second=False):
        v = (
            await call("reconfirm_order", confirmation_id=s["pending"])
            if second
            else await call("preview_order")
        )
        s.update(
            pending=v["confirmation_id"],
            repeat=(v["over_budget"] or v["high_value"]) and not second,
        )
        lines = ", ".join(
            f"{i['quantity']} × {i['name']} from {i['restaurant']}" for i in v["items"]
        )
        warning = (
            " Above your ₹%s budget." % p["budget"] if v["over_budget"] else ""
        ) + (" Above ₹2,000." if v["high_value"] else "")
        question = (
            "Confirm this amount again with yes?"
            if second
            else "Shall I place this order? Reply yes."
        )
        return (
            "preview",
            f"{lines} · ₹{v['total']} · {v['eta']} min to {p['address']}.{warning} {question}",
        )

    offer = s.pop("replacement_offer", None)
    if offer and t in ("replace cart", "replace my cart"):
        if time.time() > offer["until"]:
            return "ask", "That suggestion expired. What would you like to search for?"
        await call("replace_cart", dish_id=offer["id"], quantity=offer["qty"],
                   expected_version=offer["version"])
        return await preview()
    if offer and t in ("yes", "confirm", "haan", "ha", "han", "yes please", "हाँ", "haan ji"):
        s["replacement_offer"] = offer
        return "ask", "Your cart is unchanged. Type “replace cart” to replace all items, or “no” to keep them."
    if t in ("yes", "confirm", "haan", "ha", "han", "yes please", "हाँ", "haan ji"):
        if not s.get("pending"):
            return "ask", "Which order should I preview first?"
        if s["repeat"]:
            return await preview(True)
        o = await call("place_order", confirmation_id=s.pop("pending"))
        s.clear()
        return (
            "placed",
            f"Order {o['order_id']} placed for ₹{o['total']}. I’ll post updates here.",
        )
    s.pop("pending", None)
    if t in ("no", "nahi", "stop", "no thanks"):
        return "stop", "No order placed. Your cart is unchanged."
    c = await call("view_cart")
    items = c["items"]
    if not items:
        s.clear()
    if re.search(r"\b(don't|do not|never|mat karo|mat karna)\b", t):
        return "stop", "I left your cart and orders unchanged."
    if re.search(r"\b(track|status|cancel|usual|reorder)\b", t):
        with transaction() as db:
            orders = history(db, actor.get())
        if not orders:
            return "ask", "No past orders yet. What would you like?"
        if "usual" in t or "reorder" in t:
            choices = Counter(
                i["id"]
                for o in orders
                if o["status"] != "CANCELLED"
                for i in o["items"]
            )
            if not choices:
                return "ask", "What should I add?"
            await call("add_to_cart", dish_id=choices.most_common(1)[0][0])
            return await preview()
        oid = re.search(r"\bo[0-9a-f]{12}\b", t)
        order = await call(
            "cancel_order" if "cancel" in t else "track_order",
            order_id="O" + oid[0][1:] if oid else orders[0]["order_id"],
        )
        return "status", order["order_id"] + " · " + order["status"]
    if t in ("show cart", "view cart", "cart", "total", "what is the total"):
        return "cart", f"{len(items)} lines · ₹{c['total']}."
    if t in (
        "preview",
        "checkout",
        "place order",
        "place the order",
        "order it",
        "confirm order",
        "order now",
    ):
        if not items:
            return "ask", "What would you like to add first?"
        return await preview()
    qtymatch = re.search(
        r"\b(?:make (?:it|that)|keep|for|order|add|get|quantity|^)(?:\s+)?(one|two|three|four|five|ten|\d+)\b",
        t,
    )
    qty = 1
    if qtymatch:
        w = qtymatch[1]
        qty = (
            int(w)
            if w.isdigit()
            else {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10}[w]
        )
    edit = re.search(
        r"make (it|that)|keep (one|two)|remove|delete|swap|replace|less spicy|kam teekha|change quantity",
        t,
    )
    old = None
    if edit:
        targets = [
            i
            for i in items
            if any(w in t.split() for w in i["name"].lower().split() if len(w) > 3)
        ]
        if len(items) == 1:
            targets = items
        if len(targets) != 1:
            return "ask", "Which dish would you like to change?"
        old = targets[0]
        if "remove" in t or "delete" in t:
            await call(
                "update_cart",
                dish_id=old["id"],
                quantity=max(0, old["quantity"] - 1) if "remove one" in t else 0,
            )
            return "cart", "Updated your cart. Say preview when ready."
        if qtymatch and not re.search("swap|replace|spicy", t):
            if (
                s.get("limit")
                and c["total"] + (qty - old["quantity"]) * old["price"] > s["limit"]
            ):
                return (
                    "ask",
                    "That would exceed your requested total. What new budget should I use?",
                )
            await call("update_cart", dish_id=old["id"], quantity=qty)
            return await preview()
        qty = old["quantity"]
    if t in (
        "something nice",
        "something good",
        "order food",
        "food",
        "hello",
        "hi",
        "kuch acha",
    ):
        return "ask", "Which cuisine or dish are you in the mood for?"
    f = filters(t)
    if (
        "limit" in s
        and not old
        and re.fullmatch(r"(?:budget |increase budget to )?₹?\d+", t)
    ):
        s["limit"] = int(re.search(r"\d+", t)[0])
        return "ask", f"I’ll use ₹{s['limit']} for this cart. What should I change?"
    if old:
        f = {**s.get("filters", {}), **f}
        if "less spicy" in t or "kam teekha" in t:
            f.pop("min_spice", None)
            f["max_spice"] = old["spice_level"] - 1
            if f["max_spice"] < 1:
                return (
                    "ask",
                    "That’s already the mildest spice level. Try another dish?",
                )
    named = next((r for r in R.values() if r["name"].lower() in t), None)
    if named:
        f["restaurant_id"] = named["id"]
    elif re.search(r"from [a-z ]+\d+", t):
        return (
            "ask",
            "I couldn’t match that restaurant. Which other restaurant should I try?",
        )
    if "max_price" in f:
        s["limit"] = f.pop("max_price")
    s["filters"] = f.copy()
    if old:
        t = re.split(r" for | with ", t)[-1] if re.search(" for | with ", t) else ""
    cuisine = next(
        (
            a
            for a in [
                "south indian",
                "north indian",
                "chinese",
                "street food",
                "healthy",
                "seafood",
                "dessert",
            ]
            if a in t
        ),
        None,
    )
    if cuisine:
        f["cuisine"] = cuisine
    terms = "paneer chicken prawn crab mutton biryani pizza dosa idli vada fried rice noodles chaat salad thali butter masala paratha khichdi tikka pav bhaji brownie rasmalai fish chole dal schezwan chilli roll jamun dabeli manchurian upma custard makhani grilled lemon jeera dum kadai".split()
    query = " ".join(w for w in terms if w in t.split())
    if re.search(r"\begg\b", t) and "egg" not in f.get("exclude_allergens", []):
        query += " egg"
    if named:
        query = ""
    if not query and not cuisine and not named and not old:
        # A generic constrained search already has its structured arguments.
        # Avoid turning e.g. “spicy vegetarian” into a literal dish name.
        generic = bool(re.search(r"\b(something|anything|kuch)\b", t) and f)
        plan = {} if generic else await interpret(raw)
        query = plan.get("query", "").lower()
        if not qtymatch:
            qty = plan.get("quantity", 1)
        if plan.get("spicy") and "max_spice" not in f:
            f["min_spice"] = 4
        if (
            not query
            and not f
            and not s.get("limit")
            and not re.search(
                "breakfast|lunch|dinner|snack|suggest|recommend|hungry|bhook", t
            )
        ):
            return "ask", "What dish or cuisine would you prefer?"
    if not 1 <= qty <= 50:
        return "ask", "How many portions between 1 and 50?"
    remaining = c["total"] - (old["quantity"] * old["price"] if old else 0)
    if "limit" in s:
        f["max_price"] = (s["limit"] - remaining) // qty
    result = await call("search_restaurants", query=query.strip(), **f)
    options = [
        d
        for r in result["restaurants"]
        for d in r["matches"]
        if (not old or d["id"] != old["id"])
        and all(w in d["name"].lower() for w in query.split())
    ]
    browsing = re.search(r"\b(suggest|show|list|find|recommendations|options|browse)\b", t)
    if not options:
        async def alternatives(params):
            matches = await call("search_restaurants", query=query.strip(), **params)
            return [d for r in matches["restaurants"] for d in r["matches"]
                    if all(w in d["name"].lower() for w in query.split())
                    and (not old or d["id"] != old["id"])]

        if remaining and "limit" in s and not old:
            standalone = await alternatives({**f, "max_price": s["limit"] // qty})
            if standalone:
                d = min(standalone, key=lambda i: (i["eta"], i["price"], -i["rating"]))
                msg = (f"Your cart is already ₹{remaining}. With a ₹{s['limit']} maximum, "
                       f"you have ₹{max(0, s['limit'] - remaining)} left. "
                       f"On its own, {qty} × {d['name']} from {d['restaurant']} "
                       f"fits at ₹{qty*d['price']} in {d['eta']} min.")
                if browsing:
                    return "suggest", msg + " Your cart is unchanged."
                s["replacement_offer"] = dict(id=d["id"], qty=qty, version=c["version"],
                                               until=time.time()+300)
                return "ask", msg + " Replace all cart items with this? Type “replace cart” or “no”."

        if "max_eta" in f:
            slower = await alternatives({k:v for k,v in f.items() if k != "max_eta"})
            if slower:
                d = min(slower, key=lambda i: i["eta"])
                return "refuse", (f"No match within {f['max_eta']} min in {p['city']}. "
                    f"The fastest otherwise matching option is {d['name']} "
                    f"at ₹{d['price']*qty} in {d['eta']} min. Your cart is unchanged. "
                    "Would you like to retry with a longer delivery time?")
        if "max_price" in f:
            costlier = await alternatives({k:v for k,v in f.items() if k != "max_price"})
            if costlier:
                d = min(costlier, key=lambda i: i["price"])
                return "refuse", (f"The lowest matching total in {p['city']} is "
                    f"₹{remaining+qty*d['price']} including your existing cart of ₹{remaining}. "
                    f"Your maximum is ₹{s['limit']}. Nothing added. Would you like a different dish?")
        constraints = [p["diet"] + " profile"]
        if f.get("veg"): constraints.append("vegetarian")
        excluded = sorted(set(p["allergens"]) | set(f.get("exclude_allergens",[])))
        if excluded: constraints.append("excluding " + ", ".join(excluded))
        if "min_spice" in f: constraints.append(f"spice {f['min_spice']}–5")
        if "max_eta" in f: constraints.append(f"within {f['max_eta']} min")
        if "limit" in s: constraints.append(f"₹{s['limit']} cart maximum")
        target = query.strip() or f.get("cuisine") or "dish"
        return "refuse", (f"No {target} at an open restaurant in {p['city']} matches "
                            + ", ".join(constraints) + ". Nothing added. Which other dish should I check?")
    period = next(
        (a for a in ["breakfast", "lunch", "snack", "dinner"] if a in t), daypart()
    )
    preferred = {
        "breakfast": "idli|dosa|upma|paratha",
        "lunch": "thali|rice|biryani|salad",
        "snack": "pav|chaat|puri|vada",
        "dinner": "paneer|dal|biryani|khichdi",
    }[period]

    def rank(d):
        return (
            remaining + qty * d["price"] > p["budget"],
            not bool(re.search(preferred, d["name"], re.I)),
            -d["rating"],
            d["eta"],
            d["price"],
        )

    choices = sorted(options, key=rank)
    d = choices[0]
    if browsing:
        return (
            "suggest",
            period.title()
            + " picks — "
            + " · ".join(
                f"{i['name']} ₹{i['price']} ({i['eta']} min)" for i in choices[:3]
            )
            + ". Which would you like?",
        )
    if old:
        await call("update_cart", dish_id=d["id"], quantity=qty, replace_id=old["id"])
    else:
        await call("add_to_cart", dish_id=d["id"], quantity=qty)
    return await preview()
