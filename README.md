# Twiggy Genie

**Conversational food ordering through a web assistant and the Model Context Protocol (MCP).** Built for the India AI Open Round 2 engineering challenge.

> Order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I am vegetarian.

Genie searches open restaurants, checks dishes against the customer's profile, updates the cart and asks for approval. In a local Bengaluru test, it found **Mysore Masala Dosa (Regular) for ₹272 with a 17-minute ETA**. The customer could change the quantity, decline the order or approve the preview.

Twiggy simulates ordering and delivery. It does not charge customers or dispatch couriers.

| Catalogue | MCP tools | Unit tests | Sample tasks completed |
| --- | --- | --- | --- |
| 120 restaurants · 3,000 dishes · 6 cities | 8 required + 3 supporting | 18 passed | 35/40 (87.5%) |

[Quick start](#quick-start) · [Architecture](#architecture) · [MCP setup](#mcp-setup) · [Checkout](#checkout) · [Evaluation](#evaluation) · [Deployment](#deployment) · [Troubleshooting](#troubleshooting)

## Quick start

Run commands from the project root, where `run.py` and `requirements.txt` live. Install **Python 3.12**. The web client uses HTML, CSS and JavaScript served by FastAPI. No npm installation, separate frontend server or external database is required.

### Windows local demo

Run `Start-Local-Demo.cmd` from the project folder, or use PowerShell in VS Code.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:OTP_DEMO = "1"
$env:HOST = "127.0.0.1"
.\.venv\Scripts\python.exe run.py
```

### Linux or macOS local demo

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
HOST=127.0.0.1 OTP_DEMO=1 python run.py
```

Open [Twiggy Genie](http://127.0.0.1:8000). Choose **Create account**, enter a test address, select Bengaluru and vegetarian, and set a ₹500 budget. Enter the six-digit code printed in the server terminal. Stop the server with Ctrl+C.

**Local demo codes are for development only.** They exercise the verification flow without establishing mailbox ownership. Keep this mode on loopback. It uses a separate database from email-verified accounts.

### Choose the right server

| Use case | Start command | Default address | Authentication |
| --- | --- | --- | --- |
| Local UI demo | `Start-Local-Demo.cmd` | `127.0.0.1:8000` | Password and terminal code |
| Customer website | `python run.py` with SMTP configured | `127.0.0.1:8000` | Password and email code |
| Automated evaluation | `python eval_server.py` | `127.0.0.1:8001` | Fresh bearer token from `/api/eval/token` |

Run one customer mode at a time. The evaluation service can run alongside it. **Give evaluators the evaluation service base URL** so both `POST /api/eval/token` and `/mcp` resolve on that same host. The customer service deliberately returns 404 for token creation.

## Try an order

1. Start with an empty cart and the Bengaluru profile above. Leave coordinates blank to use the city reference point.
2. Send the request at the top of this page. Watch the tool trace and the live cart. The preview includes quantity, restaurant, total, ETA and address.
3. Say **“Make it two”**. Two ₹272 portions exceed the requested limit. Genie asks about the budget before changing the quantity.
4. Say **“Keep one”**, review the new preview and reply **“yes”**. The simulator creates an order and returns its ID.
5. Ask **“Track order”**. To test cancellation, ask **“Cancel order”** before preparation starts.

The selected dish can change with location, profile restrictions, cart contents and time of day.

| What to try | Expected behavior |
| --- | --- |
| “Make it two” with an empty cart | Ask which dish to change |
| “Swap the paneer for something less spicy” | Find an eligible dish with a lower spice level when the target is identifiable |
| “Show vegetarian dishes under ₹250” | Suggest options without adding them |
| “Order my usual” | Try the most frequent dish across the last 20 receipts, excluding cancelled orders |
| “Bhai ₹300 ke andar kuch spicy veg mangwa do, peanuts nahi chahiye” | Interpret common Romanized Hinglish terms and apply the same filters |
| “No” after a preview | Leave the cart intact and stop checkout |

If an existing cart consumes the available budget, Genie can suggest a standalone replacement. Type **“replace cart”** to authorize replacing all items. A plain “yes” cannot accept this replacement. A version check protects changes made since the suggestion. Checkout still requires a new preview and approval.

## Architecture

```mermaid
flowchart TD
    UI["Browser chat and cart"] --> API["FastAPI"]
    API --> Agent["Genie agent"]
    Agent -->|"Optional search interpretation"| LLM["Groq"]
    Agent -->|"In-process SDK call"| Tools["FastMCP tool registry"]
    Clients["External MCP clients"] -->|"Streamable HTTP /mcp"| Tools
    API -->|"REST tool calls"| Tools
    Tools --> Commerce["Commerce rules"]
    Commerce --> Catalog["Official JSON catalogue"]
    Commerce --> DB[("SQLite")]
    DB --> Status["Order status from saved ETA"]
    Status -->|"Server-sent events"| UI
```

Genie and external MCP clients use the same registered tool functions. The web agent calls the SDK in-process. Remote clients discover tools and invoke them through Streamable HTTP. The server resolves the user from the bearer token before running a protected operation.

| Component | Implementation |
| --- | --- |
| Web client | [web/](web/) contains the responsive chat, live cart, menu, account forms and browser speech controls |
| Application | [app.py](app.py) handles authentication, REST, chat streaming, invitations, SSE and MCP routing |
| Authentication | [verification.py](verification.py) issues and checks one-time codes |
| Agent | [agent.py](agent.py) interprets requests, ranks dishes and manages follow-up turns |
| MCP | [tools.py](tools.py) registers typed tools with the official Python MCP SDK |
| Commerce | [commerce.py](commerce.py) loads the catalogue, checks eligibility, calculates ETA and manages SQLite transactions |
| Evaluation | [evaluate.py](evaluate.py) runs the supplied intents. [smoke.py](smoke.py) exercises HTTP and the official MCP client |

See [ARCHITECTURE.md](ARCHITECTURE.md) for the transaction boundaries, agent decisions and storage design.

### How Genie decides when to act

Genie reads the current cart and extracts constraints such as cuisine, quantity, maximum spend, delivery time, spice and excluded allergens. A vague request or an ambiguous edit triggers one question. A sufficiently specific order request can add a matching dish and generate a preview. Suggestions leave the cart unchanged.

Search ranks eligible dishes by budget fit, meal period, dish rating, ETA and price. The default path uses local language rules. Optional Groq tool calling can interpret selected requests that lack recognized dish terms. The model can propose search arguments. Checkout authority stays in application code.

### Catalogue and persistent data

The supplied [dataset](data/README.md) covers Bengaluru, Mumbai, Delhi, Hyderabad, Chennai and Pune. The application loads `restaurants.json` and `dishes.json` into memory at startup and preserves the original IDs. Each restaurant has 25 dishes. The CSV copies are available for inspection. [intents.json](data/intents.json) contains the 40 evaluation prompts and expectations.

| SQLite table | Purpose |
| --- | --- |
| `users` | Account details, password hash and JSON state containing the profile, cart, cart version, preview and conversation state |
| `sessions_v2` | Hashed bearer tokens, owner, expiry and session scope |
| `challenges` | Temporary verification challenges, code digest, remaining attempts and pending account data |
| `orders` | Owner, placement time, receipt snapshot and cancellation flag |
| `invites` | Hashed group invitation, owner and expiry |
| `simulator_meta` | Records migration to ETA-based order timing |

SQLite initializes automatically. With the default database name, the customer, terminal demo and evaluation databases are `twiggy.db`, `twiggy.db.demo.db` and `twiggy.db.eval.db` respectively.

## Configuration

### Enable email verification

Stop the local demo. In PowerShell, clear the demo flag if you set it manually. Create the private configuration file only if it is missing.

```powershell
Remove-Item Env:OTP_DEMO -ErrorAction SilentlyContinue
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Set the SMTP values in `.env` for a sender that supports STARTTLS. The application uses password authentication and defaults to port 587. Use credentials issued by your email provider for this purpose. Start `Start-Windows.cmd` or run `.\.venv\Scripts\python.exe run.py`.

| Variable | Default or purpose |
| --- | --- |
| `HOST`, `PORT` | Customer defaults to `127.0.0.1` and `8000`. The evaluator defaults to `8001` |
| `DB` | SQLite path, default `twiggy.db` |
| `SMTP_HOST`, `SMTP_PORT` | Outgoing mail server and STARTTLS port |
| `SMTP_USER`, `SMTP_PASSWORD` | Sender credentials for verification email |
| `SMTP_FROM` | Optional authorized sender address. Defaults to `SMTP_USER` |
| `OTP_DEMO` | Set to `1` only for local terminal verification |
| `GROQ_API_KEY`, `GROQ_MODEL` | Optional provider credentials and a model that supports tool calling |
| `PUBLIC_HOST` | Comma-separated public MCP hostnames without scheme or path |
| `BASE_URL` | Target for the evaluation and integration scripts, default `http://127.0.0.1:8001` |
| `STEP_SECONDS` | Legacy migration setting only. New orders follow the saved ETA |

`run.py` loads `.env` without overriding existing shell variables. The evaluator and test scripts read the process environment directly. Leave Groq variables unset to reproduce the local evaluation. Enabling Groq can send user request text to the provider and may incur charges.

Signup defers account creation until verification succeeds. Login checks the password before sending another code. Codes expire after five minutes, allow five attempts and have a 60-second resend cooldown. Session tokens expire after 24 hours. Logout revokes the current session. The web client keeps its token in browser session storage.

## MCP setup

### 1. Start the isolated evaluation service

Open a separate PowerShell terminal in the project root.

```powershell
.\.venv\Scripts\python.exe eval_server.py
```

### 2. Create a test user

In a second terminal, run the following commands. Every call creates a fresh user and empty cart.

```powershell
$base = "http://127.0.0.1:8001"
$profile = @{
    diet = "veg"
    allergens = @("peanut")
    city = "Bengaluru"
    budget = 500
} | ConvertTo-Json

$session = Invoke-RestMethod -Method Post -Uri "$base/api/eval/token" -ContentType "application/json" -Body $profile
$token = $session.token
$headers = @{ Authorization = "Bearer $token" }
```

The response has this form.

```json
{"token":"<opaque-user-token>"}
```

### 3. Connect an MCP client

Choose **Streamable HTTP**, use `http://127.0.0.1:8001/mcp` and send `Authorization: Bearer <opaque-user-token>`. Use `tools/list` to inspect the input and output schemas. The optional Inspector CLI example requires Node.js and npm.

```powershell
npx -y @modelcontextprotocol/inspector --cli "$base/mcp" --transport http --header "Authorization: Bearer $token" --method tools/call --tool-name view_cart
```

For a Python-only integration check, run `.\.venv\Scripts\python.exe smoke.py`. It uses the official MCP client against the running evaluator.

### Tool reference

| Tool | Example arguments | Behavior |
| --- | --- | --- |
| `search_restaurants` | `{"veg":true,"max_price":299,"max_eta":30,"min_spice":4,"exclude_allergens":["peanut"]}` | Return matching dishes grouped by open local restaurants |
| `get_menu` | `{"restaurant_id":"R001"}` | Return eligible menu items |
| `add_to_cart` | `{"dish_id":"D0001","quantity":1}` | Increment a dish quantity |
| `view_cart` | `{}` | Return lines, total, ETA, cart version and approval flags |
| `preview_order` | `{}` | Generate a five-minute confirmation ID |
| `place_order` | `{"confirmation_id":"<latest-id>"}` | Consume the approved preview and create a receipt |
| `track_order` | `{"order_id":"<order-id>"}` | Return the owner's current order status |
| `cancel_order` | `{"order_id":"<order-id>"}` | Cancel during PLACED or ACCEPTED |
| `update_cart` | `{"dish_id":"D0001","quantity":0}` | Set quantity, remove with zero or supply `replace_id` for a swap |
| `replace_cart` | `{"dish_id":"D0001","expected_version":3,"quantity":1}` | Replace all items if the cart version still matches |
| `reconfirm_order` | `{"confirmation_id":"<first-id>"}` | Rotate the ID for an order requiring a second approval |

The first eight tools implement the challenge contract. Search also accepts `query`, `cuisine`, `city`, `diet`, `restaurant_id`, `min_rating` and `max_spice`. Prices are rupees per portion. ETA is in minutes. Spice levels range from 1 to 5. The agent calculates the remaining cart budget before setting a per-portion price limit.

## Checkout

### Try the same operations over REST

The REST adapter accepts JSON at `POST /api/tools/{name}`. This example uses the fresh Bengaluru evaluation token created above. It previews one portion of D0001 for ₹343. It asks before placing an order and handles both approval paths.

```powershell
function Invoke-TwiggyTool {
    param([string]$ToolName, [hashtable]$Arguments = @{})
    $request = @{
        Method      = "Post"
        Uri         = "$base/api/tools/$ToolName"
        Headers     = $headers
        ContentType = "application/json"
        Body        = ($Arguments | ConvertTo-Json -Depth 8)
        ErrorAction = "Stop"
    }
    Invoke-RestMethod @request
}

Invoke-TwiggyTool "add_to_cart" @{ dish_id = "D0001"; quantity = 1 }
$preview = Invoke-TwiggyTool "preview_order"
$preview.items | Format-Table name, quantity, price, restaurant
$preview | Select-Object total, eta, over_budget, high_value | Format-List
$approved = (Read-Host "Approve this simulated order? Type yes") -eq "yes"

if ($approved -and ($preview.over_budget -or $preview.high_value)) {
    $preview = Invoke-TwiggyTool "reconfirm_order" @{ confirmation_id = $preview.confirmation_id }
    $approved = (Read-Host "Confirm the total of INR $($preview.total) again? Type yes") -eq "yes"
}
if ($approved) {
    $order = Invoke-TwiggyTool "place_order" @{ confirmation_id = $preview.confirmation_id }
    Invoke-TwiggyTool "track_order" @{ order_id = $order.order_id }
}
```

To exercise the second approval, create a new evaluation user and change the quantity to seven. The total becomes ₹2,401. Attempting to place that cart with the first ID fails.

### Why approval lives in the backend

```mermaid
flowchart TD
    Cart["Cart"] --> Preview["Preview with five-minute ID"]
    Preview --> Approve{"User approves?"}
    Approve -->|No| Stop["Keep cart"]
    Approve -->|Yes| Flag{"Over budget or above ₹2,000?"}
    Flag -->|Yes| Rotate["Rotate ID and display total"]
    Rotate --> Again{"User approves again?"}
    Again -->|No| Stop
    Again -->|Yes| Validate["Validate owner, expiry and cart"]
    Flag -->|No| Validate
    Validate -->|Valid| Place["Save receipt and clear cart"]
    Validate -->|Invalid| Retry["Request fresh preview"]
```

A confirmation ID binds a particular user to a particular cart snapshot. The backend checks the token hash, expiry and recomputed cart inside a SQLite transaction. Editing the cart, changing the profile, adding a group item or requesting another preview invalidates the earlier approval. Successful checkout consumes the preview, saves the receipt, clears the cart and revokes the group link in one transaction.

Genie waits for an affirmative message. An external MCP client must also show the preview and collect consent. A valid ID demonstrates that the client obtained a preview. It cannot independently prove that a person clicked an approval button.

### Business rules

| Rule | Enforcement |
| --- | --- |
| User ownership | The bearer session selects the user. Cart and order tools do not accept a caller-selected owner |
| Diet | `veg` allows vegetarian dishes. `jain` also requires the Jain flag. `eggetarian` allows veg and egg. `nonveg` permits all categories subject to other restrictions |
| Allergens | The profile supports peanut, tree_nut, dairy, egg, gluten, soy and shellfish. The backend checks catalogue tags and conservative name matches |
| Budget | An explicit “under ₹300” request allows at most ₹299. A total above the stored default budget or above ₹2,000 requires additional approval |
| Restaurant availability | The dataset's `is_open` flag and delivery city are checked when selecting and validating items |
| Untrusted descriptions | Restaurant descriptions are excluded from tool outputs and agent planning. An injected instruction cannot change the checkout rules |
| Group contributions | Both profiles must allow the dish. An invitation permits adding items only. The host owns checkout |

Catalogue tags cannot establish real-world allergen safety or cross-contact risk. The simulation relies on the supplied data. Store persistent dietary restrictions in the profile so they apply to direct tool calls as well as chat.

## Delivery and live tracking

Twiggy calculates the great-circle distance between the restaurant and the supplied customer coordinates. When coordinates are absent, it uses a reference point in the selected city. The address text is displayed but does not trigger geocoding.

```text
Travel minutes = ceil(distance in km × 60 / 25)
Dish ETA       = prep minutes + travel minutes
Cart ETA       = maximum dish ETA in the cart
```

For example, a dish with 15 minutes of preparation and a 5 km journey has a 27-minute ETA. The simulator assumes 25 km/h and parallel delivery for a multi-restaurant cart. It charges only catalogue prices.

Status follows elapsed time since checkout and the ETA saved on the receipt. Each stage scales with the order's own ETA.

| Stage | 15-minute order | 30-minute order | 45-minute order |
| --- | ---: | ---: | ---: |
| PLACED | Immediately | Immediately | Immediately |
| ACCEPTED | 1 min | 2 min | 3 min |
| PREPARING | 2 min 30 sec | 5 min | 7 min 30 sec |
| OUT_FOR_DELIVERY | 10 min | 20 min | 30 min |
| DELIVERED | 15 min | 30 min | 45 min |

Customers can cancel during PLACED and ACCEPTED. Cancellation is final. Restarting the server preserves progress because the simulator reads the stored placement time. The authenticated event stream checks for updates once per second. That interval controls refresh frequency, independently of delivery timing.

## Group orders, voice and recommendations

**Group ordering.** The host selects **Group order → Create link**. A friend opens the link in a separate browser profile, signs in, selects the host's city and adds dishes through **Group menu**. Chat still uses the friend's own cart. The host sees contributions through the live cart and decides whether to check out. A new invitation replaces the previous one. Invitations expire after one hour, on revocation or at checkout. Use an accessible HTTPS address for different devices.

**Voice and Hinglish.** Tap the microphone, review the transcript and send it. Enable **Audio on** to hear replies. Speech availability depends on browser support, microphone permission and the browser's speech service. Common Romanized phrases are supported. Review the preview when a phrase is ambiguous.

**Meal suggestions.** The agent uses India Standard Time. It favors breakfast from 05:00, lunch from 11:00, snacks from 16:00 and dinner from 19:00 until 05:00. The app uses time of day for recommendations. It has no live weather integration.

## HTTP reference

[Interactive REST documentation](http://127.0.0.1:8000/docs) is available while the customer server runs. Protected endpoints expect the `Authorization` header with a bearer token.

| Method and path | Purpose |
| --- | --- |
| `POST /api/signup` | Start signup with `email`, `password` and a nested `profile` containing the delivery address |
| `POST /api/login` | Check credentials and start a new verification challenge |
| `POST /api/verify` | Exchange `challenge` and six-digit `code` for a session token |
| `POST /api/logout` | Revoke the current session |
| `GET /api/me` | Read profile, cart, recent orders and meal period |
| `PUT /api/profile` | Submit the profile and invalidate outstanding previews |
| `POST /api/chat` | Submit `{"text":"show cart"}` and read newline-delimited JSON events named `tool`, `delta` and `done` |
| `GET /api/events` | Subscribe to cart and order changes through Server-Sent Events |
| `POST /api/share` | Create a group invitation |
| `DELETE /api/share` | Revoke the current invitation |
| `POST /api/contribute` | Send `invite`, `dish_id` and `quantity` from 1 to 10 |
| `POST /api/tools/{name}` | Invoke a registered tool through REST |
| `POST /api/eval/token` | Create a disposable evaluation user on the judge service only |
| `/mcp` | Connect a Streamable HTTP MCP client |

## Evaluation

### Reproduce the run

Start `eval_server.py` on port 8001 with no Groq credentials. In a second terminal at the project root, run these commands.

```powershell
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe smoke.py
.\.venv\Scripts\python.exe evaluate.py
```

On Linux or macOS, replace `.\.venv\Scripts\python.exe` with `python` in the activated environment. The scripts create disposable accounts and simulated receipts. Each evaluation overwrites [results.json](results.json). Set `BASE_URL` in the client terminal to target a different evaluation instance.

| Test suite | Coverage |
| --- | --- |
| [test_auth.py](test_auth.py) | Guest denial, wrong credentials, expiry, attempt limits, replay and logout |
| [test_rules.py](test_rules.py) | Approval expiry, restaurant closure, injection filtering, swaps, budget checks, stage boundaries, cancellation and restart recovery |
| [test_search.py](test_search.py) | All six cities, explicit cart replacement, changes during an offer and delivery deadlines |
| [smoke.py](smoke.py) | Real HTTP and MCP calls, per-user isolation, group edits, duplicate checkout, high-value confirmation and multi-turn chat |
| [evaluate.py](evaluate.py) | All 40 official sample intents, with new accounts and simulated affirmative follow-ups where appropriate |

### Measured local results

The reference run used Python 3.12.16, SQLite and the local planner. All 18 unit tests and the HTTP/MCP integration checks passed.

| Metric | Result |
| --- | ---: |
| Sample intents | 40 |
| Successful tasks | 35 |
| Task success rate | 87.5% |
| Detected constraint violations | 0 |
| Average tool calls per task | 3.15 |
| Average end-to-end latency | 344.975 ms |
| LLM API cost for the run | USD 0 |

Timing starts after user provisioning and includes chat streaming, state checks and confirmation turns. Tool counts include follow-up calls. The grader inspects catalogue records, cart state and receipt data. It also checks clarification and refusal behavior for relevant cases. A permitted refusal can count as a success. An unavailable dish can still count as a failure when the intent expects an actual order.

These figures describe a local rule-based evaluation. The grader does not cover every interpretation of a request, and the hidden competition score is unknown. The script does not calculate provider billing. For a model-enabled run, configure both server and grader environments and use provider usage records for cost.

### What failed and what changed

| Intent IDs | Request | Observed outcome |
| --- | --- | --- |
| 5 | Ten paneer biryanis in Pune | No eligible open local match. This case could not reach the second confirmation |
| 15, 29 | Chicken biryani for two in Delhi and Pune | No qualifying local match. Genie asked for another dish |
| 20, 34 | Vegetarian dessert under ₹150 without tree nuts in Mumbai and Hyderabad | No qualifying dessert. The cart stayed empty |

The test suite exercises the expensive-order requirement independently with seven portions of D0001. The first confirmation ID is rejected, the second is accepted once, and replay fails. Search also distinguishes a full cart from a missing catalogue match. It can now offer an eligible replacement without silently deleting the current cart.

Intent 6 asks for “Spice House 7” while the supplied R007 record is “Dosa Junction 7”. The grader accepts a request for clarification in that case. A separate test inspects the actual R007 result to verify that the injected description is absent.

## Deployment

### Docker

The root [Dockerfile](Dockerfile) starts the customer service as an unprivileged user. Configure SMTP before testing customer signup. Keep the data volume writable by the container user.

```bash
docker build -t twiggy-genie .
docker run --rm --env-file .env -e HOST=0.0.0.0 -e PORT=8000 -e DB=/store/twiggy.db -p 8000:8000 -v twiggy-data:/store twiggy-genie
```

For a separate local evaluation container, use a dedicated volume and the evaluator command.

```bash
docker run --rm -e PORT=8001 -p 127.0.0.1:8001:8001 -v twiggy-eval:/store twiggy-genie python eval_server.py
```

### Hosted services

1. Create two services from the same repository. Use the default Docker command for customers and `python eval_server.py` for judges.
2. Give each service its own HTTPS hostname. Set `PUBLIC_HOST` to that service's hostname without a scheme or path. Bind to `0.0.0.0` and use the platform's `PORT`.
3. Use a persistent, writable SQLite directory for the customer service. Keep the two databases separate. Run one process per service because conversation locks are process-local.
4. Configure SMTP only on the customer service. Keep terminal OTP mode disabled. Add request limits for login, OTP, evaluation account creation, chat and shared links.
5. Preserve streaming responses through the proxy. Verify customer signup, the evaluation token endpoint and an authenticated MCP call through the deployed hostnames.

### Repository checklist

Commit the Python source, `web/`, permitted catalogue files, tests, `requirements.txt`, `.env.example`, Docker configuration, architecture notes and evaluation report. Keep `.env`, virtual environments, database files, OTPs and bearer tokens private. Check the challenge's dataset redistribution terms before publishing supplied data.

The [GitHub Actions workflow](.github/workflows/check.yml) installs dependencies, runs unit tests, starts the evaluation service, exercises MCP and checks the sample results. Its configured threshold is at least 35 successful tasks with zero detected violations.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| `.env` is missing | Copy `.env.example` into the project root for SMTP mode. The local demo can run without it |
| Verification email fails | Check the SMTP host, STARTTLS port, authorized sender and credentials. Restart the server after changing settings |
| `404` on `/api/eval/token` | Use the evaluator on port 8001. The customer service disables this route |
| `401` at `/mcp` | Obtain a fresh token from the same service and include the bearer header |
| MCP rejects the public host | Match `PUBLIC_HOST` to the hostname forwarded by the deployment proxy |
| No matching dishes | Check city, cart total, diet, exclusions and ETA. Verify coordinates if supplied. Keep allergy restrictions intact |
| Confirmation expired | Review the current cart and request a fresh preview. Group edits and profile updates invalidate old IDs |
| A group link opens on the host's computer only | Share a reachable HTTPS URL. Loopback addresses point to the device opening the link |
| No `node_modules` directory | The application uses Python and browser-native JavaScript. Only the optional Inspector CLI uses npm |

## Scope and limitations

The catalogue is static and restaurant availability follows the dataset flag. ETA uses straight-line distance and a fixed speed. The default parser supports a limited set of ordering expressions. Free-form multi-dish requests can require clarification. Browser speech, live SMTP delivery, paid model calls and hosted deployment depend on external configuration and were outside the measured local evaluation.

