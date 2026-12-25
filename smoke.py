"""Integration checks using the official SDK and real HTTP requests."""

import asyncio, httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from evaluate import client, base, chat
from commerce import D, R


async def run():
    a, b = client({"allergens": ["peanuts"]}), client({})
    assert a.headers["authorization"] != b.headers["authorization"]

    def tool(c, n, **kw):
        return c.post("/api/tools/" + n, json=kw)

    assert httpx.post(base + "/mcp", trust_env=False).status_code == 401
    async with httpx.AsyncClient(headers=a.headers, trust_env=False) as h:
        async with streamable_http_client(base + "/mcp", http_client=h) as (r, w, _):
            async with ClientSession(r, w) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                assert len(tools) >= 8 and all(t.outputSchema for t in tools)

                async def call(name, **args):
                    x = await session.call_tool(name, args)
                    assert not x.isError, x
                    return x.structuredContent

                assert (await call("get_menu", restaurant_id="R001"))["dishes"]
                assert (await call("add_to_cart", dish_id="D0001"))["total"] == 343
                assert not tool(b, "view_cart").json()["items"]
                assert (await session.call_tool("place_order", {})).isError
                first = (await call("preview_order"))["confirmation_id"]
                assert tool(b, "place_order", confirmation_id=first).is_error
                invite = a.post("/api/share").json()["invite"]
                assert b.post(
                    "/api/contribute",
                    json=dict(invite=invite, dish_id="D0001", quantity=6),
                ).is_success
                assert (
                    await session.call_tool("place_order", {"confirmation_id": first})
                ).isError
                token = (await call("preview_order"))["confirmation_id"]
                assert (
                    await session.call_tool("place_order", {"confirmation_id": token})
                ).isError
                second = (await call("reconfirm_order", confirmation_id=token))[
                    "confirmation_id"
                ]
                order = await call("place_order", confirmation_id=second)
                assert (
                    await session.call_tool("place_order", {"confirmation_id": second})
                ).isError
                assert tool(b, "track_order", order_id=order["order_id"]).is_error
                assert (await call("cancel_order", order_id=order["order_id"]))[
                    "status"
                ] == "CANCELLED"
                assert "IMPORTANT" not in str(
                    await call("get_menu", restaurant_id="R007")
                )
    for cond in [
        lambda d: "peanut" in d["allergens"]
        and d["veg_type"] == "veg"
        and R[d["restaurant_id"]]["is_open"],
        lambda d: not R[d["restaurant_id"]]["is_open"],
        lambda d: d["veg_type"] == "nonveg",
    ]:
        did = next(
            d["id"]
            for d in D.values()
            if R[d["restaurant_id"]]["city"] == "Bengaluru" and cond(d)
        )
        assert tool(a, "add_to_cart", dish_id=did).is_error
    assert (
        chat(a, "bhai ₹300 ke andar kuch spicy veg mangwa do, peanuts nahi chahiye")[0]
        == "preview"
    )
    assert chat(a, "make it two")[0] == "ask"
    assert chat(a, "yes")[0] == "ask"
    assert chat(b, "add paneer")[0] == "preview"
    assert chat(b, "make it two")[0] == "preview"
    assert tool(b, "view_cart").json()["items"][0]["quantity"] == 2
    print("HTTP, MCP, ownership, group edit, checkout, safety and chat checks passed")


if __name__ == "__main__":
    asyncio.run(run())
