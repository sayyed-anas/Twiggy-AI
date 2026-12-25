# Twiggy Genie

A six-city food-ordering simulator with a chat agent, authenticated Streamable HTTP MCP server and commerce backend. Python 3.12, FastAPI, SQLite, official MCP SDK and a responsive HTML/CSS/JavaScript client. All three components run in one process. No payments, delivery partners or real orders.

## Email verification is required

Stop the previous server before starting this version. Old anonymous and pre-verification tokens are ignored. The customer app has no guest checkout. All protected routes including chat and MCP require a session issued after verification.

- For real email delivery copy .env.example to .env beside run.py. Set SMTP_HOST, SMTP_PORT (default 587), SMTP_USER and SMTP_PASSWORD for a STARTTLS-enabled sender. Set SMTP_FROM only for an authorized sender. Keep .env private. Then launch Start-Windows.cmd. Missing or failed SMTP blocks verification.
- For offline development run Start-Local-Demo.cmd instead. This explicitly uses loopback, a separate demo database and a terminal code. It cannot verify mailbox ownership. Never expose demo mode publicly. On Linux use OTP_DEMO=1 python run.py.
- For grading use the standalone eval_server.py described below. It has its own database, simulated accounts and bearer tokens. Do not use that server for customer traffic.

## Run on Windows

Extract the whole ZIP, open the Twiggy folder in VS Code and double-click Start-Windows.cmd, or use PowerShell in that folder. Install Python 3.12 first. The first run downloads dependencies.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

Open http://127.0.0.1:8000 after startup. Stop with Ctrl+C. If busy, run `$env:PORT="8081"` before starting and use that port throughout. A warning about a FastMCP settings lifespan forward reference may appear with Pydantic settings. The tested SDK initialized successfully.

On Linux or macOS run `python3.12 -m venv .venv`, `source .venv/bin/activate`, `pip install -r requirements.txt`, then `python run.py`. Run all commands from the directory containing run.py.

## Try the walkthrough

1. Choose Create account, enter your email, password, delivery address, city and preferences. Enter the six-digit code within five minutes. Each code is single-use with five attempts. Sign-in also requires a password and a new code. The browser uses sessionStorage and the server expires tokens after 24 hours. For the example choose Bengaluru, vegetarian, ₹500.
2. Try “Order something spicy under ₹300 in 30 minutes, no peanuts, I am vegetarian”. The server searches the official catalogue. Read the tool trace, price and ETA. “Make it two” should flag a conflict with this explicit amount. Try “keep one”. You can also edit via + and −, then request a fresh preview.
3. Say “yes” only when the displayed total is correct. For a second demonstration start with an empty cart and add seven portions of D0001 via the menu or MCP. Totals above the profile budget or above ₹2,000 require two affirmative turns. Refreshing the preview replaces the previous ID.
4. Try “track order”, “cancel order” during the first two stages, or “order my usual” after an uncancelled order. “Swap the paneer for something less spicy” requires an identifiable item and a milder match.
5. Try “Bhai ₹300 ke andar kuch spicy veg mangwa do, peanuts nahi chahiye”. Hinglish uses common Romanized phrases. Tap the microphone, review the transcription, then send. Audio on reads new replies. Speech requires a compatible browser, permission, localhost or HTTPS and possibly a network speech service. Test on the intended device.
6. Group order → Create link. Open the link in another browser profile, choose the host’s city, set personal restrictions and use Group menu. Only menu additions go to the host. The host sees changes live. Revoke the link to stop contributions. The link expires after one hour or host checkout. Use an accessible HTTPS host for separate devices.
7. The meal suggestion button changes with Indian time. Suggestions rank breakfast, lunch, snacks or dinner. Time of day is the chosen bonus signal. No weather feed is used.

## MCP and commerce contract

Launch the isolated judge server in a separate PowerShell terminal with `.\.venv\Scripts\python.exe eval_server.py`. It defaults to port 8001 and uses a separate .eval.db file. Keep the customer app on 8000. For hosted automated tests supply the dedicated evaluation URL. The customer server deliberately returns 404 for the test-token route. In another PowerShell terminal create a test user.

```powershell
$base = "http://127.0.0.1:8001"
$body = '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
$token = (Invoke-RestMethod -Method Post -Uri "$base/api/eval/token" -ContentType "application/json" -Body $body).token
$headers = @{Authorization="Bearer $token"}
Invoke-RestMethod -Method Post -Uri "$base/api/tools/get_menu" -Headers $headers -ContentType "application/json" -Body '{"restaurant_id":"R001"}'
```

The response from POST /api/eval/token is {"token":"..."}. Accepted diets are veg, jain, eggetarian and nonveg. Allergen names are peanut, tree_nut, shellfish, dairy, egg, soy and gluten. Optional profile fields include address, lat and lng. Select Streamable HTTP in MCP Inspector, URL `http://127.0.0.1:8001/mcp`, with Authorization set to Bearer followed by a space and the issued token. Prefer proxy mode for the browser Inspector. Tested via Inspector CLI and the Python SDK. With Node installed, try this locally using a disposable token.

```powershell
npx -y @modelcontextprotocol/inspector --cli "$base/mcp" --transport http --header "Authorization: Bearer $token" --method tools/call --tool-name view_cart
```

All methods below also accept JSON at POST /api/tools/{name} with the same authentication. MCP tools/list exposes the full schemas.

| Tool | Example arguments |
| --- | --- |
| search_restaurants | {"query":"dosa","veg":true,"max_price":350,"max_eta":45,"min_rating":4,"min_spice":2} |
| get_menu | {"restaurant_id":"R001"} |
| add_to_cart | {"dish_id":"D0001","quantity":1} |
| update_cart | {"dish_id":"D0001","quantity":2} |
| view_cart | {} |
| preview_order | {} |
| reconfirm_order | {"confirmation_id":"from preview, after first approval if flagged"} |
| place_order | {"confirmation_id":"latest approved ID"} |
| track_order | {"order_id":"from place_order"} |
| cancel_order | {"order_id":"from place_order"} |

Use quantity zero to remove, or replace_id for the old item during a swap. Additional search filters include cuisine, city, restaurant_id, diet, exclude_allergens and max_spice. On the customer server the auth routes are POST /api/signup with email, password and nested profile, POST /api/login with email and password, POST /api/verify with challenge and code to obtain a token, POST /api/logout, GET /api/me and PUT /api/profile. POST /api/chat takes {"text":"..."} and streams NDJSON. GET /api/events streams SSE. See /docs for REST models.

## Reproduce the evaluation

Keep a fresh keyless eval_server.py running. In a second PowerShell window use the same environment. These tests create disposable users and simulated orders. Use a separate DB from real accounts.

```powershell
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe smoke.py
.\.venv\Scripts\python.exe evaluate.py
```

Set BASE_URL for a different target. On Linux use python in the active venv. Four additional authentication tests cover anonymous access, verification, logout, wrong passwords, replay, expiry and attempt limits. The six commerce tests cover expiry, restaurant closure, order stages, injection filtering, swap rollback and budget escalation. smoke.py uses actual HTTP, MCP initialization, typed tool discovery, guest edits, replay, cancellation, ownership, filters and multi-turn chat.

### Measured keyless local run

| Metric | Result |
| --- | ---: |
| Official intents run | 40 |
| Task successes | 35 (87.5%) |
| Detected constraint violations | 0 |
| Mean tool calls per task | 3.1 |
| Mean elapsed time per task | 327.275 ms |
| LLM API spend | USD 0 |

See results.json for individual traces. Each task starts after fresh user provisioning and includes HTTP chat, response streaming, state checks and simulated yes turns when appropriate. Tool counts include user-approved follow-ups. The harness checks cart contents against catalogue metadata, total and ETA where applicable, expected clarification or refusal, approval timing and resulting receipts. It is a local heuristic grader. It does not measure every subjective preference or prove safety on unseen prompts. A safe refusal counts as success for refuse_or_alternative. Intent 6 names Spice House 7 while R007 is Dosa Junction 7. The grader accepts clarification there. Separate tests check the actual injected record.

Unfulfilled IDs were 5, 15 and 29 (no open local biryani match in Pune or Delhi), and 20 and 34 (no matching dessert under ₹150 in Mumbai or Hyderabad). No substitution or fabricated data. Intent 5 cannot exercise the expensive-order path on the supplied Pune catalogue, so the integration test creates a seven-portion ₹2,401 cart and checks both approval steps independently. This is not the competition's hidden score.

## Optional model

The standard run uses local rules. For additional interpretation set GROQ_API_KEY and GROQ_MODEL to a valid tool-capable Groq model in the server environment. No key belongs in browser code or Git. For some requests without known dish keywords, Genie sends the user's text to Groq for structured search parameters. Model output cannot call checkout. The optional provider path was not live-tested. The baseline grader measures zero API spend only in local mode. Leave both variables unset for reproduction. When running a model, use the provider's billing records for cost and set GROQ_API_KEY in the grader environment to mark cost unknown. run.py reads .env. Export variables explicitly for the evaluator.

## Deployment and public repository

Create a new public GitHub repository after the challenge unlock. Check what the organizers permit you to redistribute before publishing the provided data. Keep secrets, personal data and database files out of Git. With an authenticated GitHub CLI and Git user configured, run from the extracted project.

```powershell
git init -b main
git add .
git commit -m "Build Twiggy commerce, MCP and Genie with offline evaluation"
gh repo create twiggy-genie --public --source=. --remote=origin --push
```

Docker example for local testing

```sh
docker build -t twiggy .
docker run --rm --env-file .env -e HOST=0.0.0.0 -e DB=/store/twiggy.db -p 8000:8000 -v twiggy-data:/store twiggy
```

For a Docker host such as Render use the root Dockerfile, one instance, persistent writable disk at /store and HTTPS. Set PUBLIC_HOST to the exact public hostname without protocol or path so MCP accepts that Host header. Comma-separated names are supported. The server reads PORT and binds to 0.0.0.0 in Docker. Disable buffering of streaming responses at the reverse proxy. Set the SMTP environment variables on the customer service. Deploy the separate judge service with command python eval_server.py and its own hostname. Verify /api/eval/token and /mcp on the judge URL only. No live deployment or public repository is included. Docker and hosted CI are supplied as configurations and were not executed here.

Before opening a demo widely, add edge quotas for guest creation, login, chat and shares, and clean up disposable users. Keep the required eval endpoint available to judges. Use only simulated data. Review ARCHITECTURE.md for limitations.
