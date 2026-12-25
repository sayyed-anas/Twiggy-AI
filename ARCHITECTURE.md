# Inside Twiggy

## Request path

The browser in web/ sends a bearer-authenticated request to app.py. Genie in agent.py interprets the turn and invokes the registered FastMCP tools through the SDK in-process. Remote clients use Streamable HTTP at /mcp. REST clients use /api/tools/{name}. The three paths share tools.py and commerce.py. No second set of checkout rules exists in the UI.

The original JSON files form a read-only in-memory catalogue indexed by original IDs on startup. data/README.md describes the official fields. SQLite stores users with profile, cart, version, pending preview and agent state as a JSON aggregate, hashed session tokens, hashed invitation capabilities and order receipts scoped to owner. This layout keeps a cart and its checkout changes in one transaction. Order history is indexed by owner and placement time. Use a single service process. For horizontal scaling, migrate to a shared database with per-cart locking and persistent conversation serialization.

## Safety decisions

The caller's identity is resolved from an expiring opaque bearer token. The API never takes a user ID to select the owner. Passwords use scrypt with random salts. The browser stores a verified session token in sessionStorage. Signup defers account creation until a six-digit email code passes. Login checks the password and challenges the mailbox again. The challenge stores a salted code digest and expires after five minutes or five failed attempts. Only a successful single-use verification issues a customer session. The evaluation process uses separate data, a separate token scope and no customer accounts. The local terminal demo uses a separate database. HTTPS and protection against script injection matter. Logout revokes the current token. Persistent guest records need retention controls in production.

Catalogue descriptions are omitted from response schemas and never passed to planning. Only selected fields reach the UI. Structured allergen tags are supplemented with a few conservative name checks. Diet and allergen checks run when searching, editing and recomputing checkout. Unknown profile allergens are rejected. Guest contributions require a valid capability and must pass both guest and host checks. A shared link grants add-only access. It does not provide the host's address or authority to order. Ingredient tags cannot address cross-contact or guarantee real-world food safety.

Cart edits increment the version and clear the preview. preview_order snapshots the complete computed cart for five minutes. The backend stores its token hash and compares the owner, expiry, snapshot and version in a SQLite write transaction. A changed price, closed restaurant, changed profile, changed cart, stale ID or consumed ID cannot authorize placement. If over the default budget or above ₹2,000 the first ID cannot place an order. reconfirm_order rotates it while preserving expiry. A single transaction writes the receipt, empties the cart, invalidates the ID and revokes the share.

Genie keeps the pending ID in private server conversation state. Only explicit affirmative replies progress it. Other messages drop conversational approval. Remote MCP clients must display the summary and ask for permission themselves. A bearer client can invoke tools directly. The ID proves a preview happened, not that a human personally clicked a button. Independent proof would require an out-of-band approval interface.

## Ask or act

A vague request, missing cart target or unmatched named restaurant triggers a question. Known dish terms, cuisine and constraints become tool arguments. Explicit amounts are applied to the remaining cart total before ranking. The default budget prioritizes affordable dishes and forces a second confirmation when exceeded. Ranking then favors the Indian meal period, dish rating, ETA and price. A milder swap uses the original spice level as a strict upper bound and updates atomically. The user's usual is the most frequent dish across the latest 20 receipts excluding cancellations. Order suggestions and constraints use a limited grammar. Arbitrary multi-dish instructions, nuanced negation and unrestricted Hindi are not reliably understood. Review previews carefully.

## Delivery and events

The supplied is_open flag is authoritative for the static simulation. ETA is prep minutes plus great-circle distance divided by 25 km/h, rounded up to minutes. Address text is displayed, not geocoded. Enter latitude and longitude for a specific delivery location. Defaults are representative city coordinates. Multiple restaurants are allowed with parallel delivery assumed, so cart ETA is the maximum item ETA. Only listed dish prices are charged.

The simulator derives status from elapsed time since placement. PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY and DELIVERED advance every STEP_SECONDS (default 20). This survives restarts without a background timer. Cancellation is accepted in the first two stages. The authenticated event stream checks for changes every second and reconnects periodically. Streaming chat uses tool events and incremental text fragments. The client renders the live cart and posts status transitions into the conversation.
