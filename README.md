# Twiggy Genie

Twiggy Genie includes a Next.js chat app, a conversational terminal agent, an offline recommender, an authenticated commerce API and eight MCP tools for the supplied six-city catalogue. Orders are simulated. No component contacts a real restaurant or payment processor.

## Live Demo & Endpoints

| Surface | URL |
|---|---|
| **Web App (Next.js on Vercel)** | [https://twiggy-genie-bay-two.vercel.app](https://twiggy-genie-bay-two.vercel.app) |
| **Commerce API (FastAPI on Render)** | [https://twiggy-genie-api-x6yn.onrender.com/health](https://twiggy-genie-api-x6yn.onrender.com/health) |
| **Interactive API Docs** | [https://twiggy-genie-api-x6yn.onrender.com/docs](https://twiggy-genie-api-x6yn.onrender.com/docs) |
| **Remote MCP Endpoint (Streamable HTTP)** | `https://twiggy-genie-api-x6yn.onrender.com/mcp` |

> Note: Render's free tier spins down after ~15 minutes of inactivity, so the first request after idle may take ~30–60 seconds to wake up.

### Quick test token (live)

```bash
curl -X POST https://twiggy-genie-api-x6yn.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Use the returned `token` as `Authorization: Bearer <token>` against `https://twiggy-genie-api-x6yn.onrender.com/mcp`.

## Run the web app

Start the API using the Python setup below. In a second PowerShell window from the project root, use Node.js 22 or newer and run

```powershell
Set-Location web
npm.cmd ci
npm.cmd run build
npm.cmd start
```

Open [Twiggy Genie](http://127.0.0.1:3000). For development use npm.cmd run dev instead of building and starting. To target another API, set GENIE_API to its base URL before starting development or building the production bundle.

Each fresh browser session starts as a Bengaluru guest with a ₹500 budget, unrestricted diet and no saved exclusions. Open Preferences to change these, sign in or create an account. Signing in switches to that account's cart. Guest data does not transfer. The browser stores a bearer token in session storage. Use only test details for this local demo.

Choose **Spicy paneer**, select a result, then type “make it two”. Expand the tool count to see the MCP calls. Review quantities, allergens and total before confirming. The cart sidebar shows the latest simulated order and checks its status every five seconds. At smaller screen sizes use the shopping bag button to open the cart. Starter images are generated illustrations of the food categories.

## Try the conversational agent

From the project root, after installing the dependencies below, run

```powershell
.\.venv\Scripts\python -m genie.chat --city Bengaluru --diet veg --exclude peanut --budget 500 --trace
```

This starts a temporary in-process MCP server and a fresh account. No separate server or model key is needed. The cart and simulated order history disappear on exit. Try these messages one at a time.

```text
order spicy paneer under 500
make it two
swap the paneer for something less spicy
yes
track
cancel
yes
exit
```

Ordering requests add a matching dish and show a preview. To browse first, say “recommend paneer” and then “select 1”. Only a standalone “yes” immediately following the preview confirms checkout. A different reply withdraws pending consent. Use “preview” to ask again, “cart” to inspect or “clear cart” to start over. “No” leaves items in the cart. Swaps search the same restaurant. Temporary limits apply during this chat. Save lasting restrictions in the account profile.

To connect to a running API, pass `--server http://127.0.0.1:8000`. With GENIE_TOKEN set in the process environment, the agent uses that account's profile and cart. Otherwise it requests a fresh evaluation token. Use HTTPS for remote hosts. The trace shows tool names and timing without arguments or credentials.

### Optional model

By default an English grammar interprets food requests. To enable model-assisted search, set GENIE_MODEL, GENIE_MODEL_URL (full OpenAI-compatible chat completions endpoint) and GENIE_MODEL_KEY in the environment. Use a provider that supports forced function calls. Only use an endpoint you trust with the text of your food requests, which may include allergies. The model proposes search filters. It has no checkout or cancellation access. If unavailable, the agent falls back to local parsing. Tests use mocked provider responses.

## Run on Windows

From the repository root with Python 3.12, run these PowerShell commands. The last command starts the commerce API.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[test]"
.\.venv\Scripts\python -m uvicorn genie.api:create_app --factory --host 127.0.0.1 --port 8000
```

Open [interactive API docs](http://127.0.0.1:8000/docs) or [check the catalogue](http://127.0.0.1:8000/health). See the [API walkthrough](docs/COMMERCE.md) for a signup-to-checkout example. On macOS or Linux use python3.12 and .venv/bin/python.

The server defaults to commerce.db. Set DATABASE_URL in the environment to use a dedicated PostgreSQL database. Startup applies Alembic migrations and imports the snapshot from data/ or GENIE_DATA_DIR. Keep databases private. Addresses and coordinates are stored in plaintext.

## Connect an MCP client

With the API running, use another PowerShell window to request a fresh test account.

```powershell
$base = 'http://127.0.0.1:8000'
$profile = '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
$session = Invoke-RestMethod "$base/api/eval/token" -Method Post -ContentType application/json -Body $profile
```

Select Streamable HTTP in MCP Inspector. Set the URL to `http://127.0.0.1:8000/mcp` and the Authorization header to `Bearer <token>`, replacing the placeholder with the value of `$session.token`. Keep it private. Each call creates an independent account with a 24-hour bearer token. Supported diets are veg, jain, eggetarian and nonveg. The default budget is ₹500 when omitted.

| Tool | Main arguments |
|---|---|
| search_restaurants | Optional cuisine, food, veg, min_rating, max_price, max_eta, spice, diet, allergens and quantity |
| get_menu | restaurant_id such as R001, plus the same optional filters |
| add_to_cart | dish_id, quantity and action (add, set, swap, remove or clear). Swap also takes replace_dish_id. Supply max_price for a whole-cart cap on add, set or swap. Omit dish_id for clear. |
| view_cart | No arguments |
| preview_order | No arguments. Show the preview and wait for an explicit yes. |
| place_order | confirmation_id from the preview. Send confirmed=true after approval. Above ₹2,000 wait for a second yes and use the new ID. |
| track_order | order_id |
| cancel_order | order_id, after explicit consent |

To host behind a TLS reverse proxy, set GENIE_MCP_HOST to the external hostname, including any nonstandard port. Preserve the Host and Authorization headers and route /mcp without rewriting the path. Use a dedicated demo database and rate-limit account creation before public exposure. The evaluation endpoint intentionally issues fresh tokens without a prior login.

## Offline terminal

Run `.\.venv\Scripts\python -m genie` separately from the repository root. No API key or server is needed. Use --data-dir PATH for another compatible snapshot or --db PATH to separate local profiles. The terminal uses genie.db and does not sign in to the commerce API.

## Try a session

```text
profile city Bengaluru
profile diet veg
profile allergens peanut,soy
profile budget 300
spicy veg under 300 in 30 minutes
select 1
make it two
profile
exit
```

Use help for commands. Changing the profile clears the selection. Use profile allergens none or profile budget none to clear that setting. Diet choices are veg, jain, eggetarian and nonveg. The last allows any diet and is the default. A city in a request updates the saved city. Set profile location LAT LNG after setting the city for a distance estimate from specific coordinates.

Try “no peanuts”, “without dairy” or “gluten free”. The catalogue tags are dairy, egg, gluten, peanut, shellfish, soy and tree_nut. This parser uses a limited grammar. Save important exclusions explicitly and check the profile before searching. A missing tag cannot establish ingredient safety. Confirm allergy concerns with the restaurant.

## Verify

```powershell
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python scripts/examples.py
.\.venv\Scripts\python scripts/check_commerce.py
.\.venv\Scripts\python scripts/check_mcp.py
.\.venv\Scripts\python scripts/eval_agent.py
```

[Recorded CLI output](docs/EXAMPLES.md) uses a fresh database for each request. The commerce check uses a disposable SQLite file unless GENIE_TEST_DATABASE_URL is set. Point it only at a dedicated test database because it migrates, seeds and writes test records. The MCP check starts a disposable local server, exercises all eight tools with the official Python client and shuts it down. See [architecture](ARCHITECTURE.md), [decisions](docs/NOTES.md) and the [build guide](TWIGGY_GENIE_BUILD_GUIDE.md).

### Local evaluation on 27 December 2026

| Metric | Observed |
|---|---:|
| Task success | 35/40 (87.5%) |
| Detected constraint violations | 0 |
| Mean tool calls per case | 2.675 |
| Mean latency per case | 61.3 ms |
| Model API cost | $0 |
| Automated test suite (`pytest -q`) | 107 passed |

The evaluation runs all supplied profiles with isolated local databases and the English parser through the official MCP client and ASGI service. It simulates yes after a preview and measures the conversation excluding setup and verification queries. It checks the cart or tracked order, applicable diet, allergens, budget and confirmation flow. Clarification and refusal cases also use response text checks. The timing excludes network and provider latency. Case 6 names a restaurant absent from this snapshot, so that case only checks the refusal to substitute another restaurant. See the [recorded cases](docs/AGENT_RUN.json) and [failure analysis](docs/FAILURES.md). Rerun before reporting results for a deployed agent.

## Hinglish & Time-of-Day Suggestions (Phase 6)

The parser normalizes common Hinglish constraint phrases while retaining every dietary, allergen, spice, ETA and budget rule:

- `"Bhai ₹300 ke andar spicy veg, peanuts se allergy hai"`
- `"yaar 400 tak teekha paneer 30 min mein bina dairy chahiye"`
- `"what should i eat right now"` uses the local hour (`breakfast`, `lunch`, `snack`, `dinner`) to suggest a meal.

## SafeBite Demo (Phase 7)

SafeBite is **disabled by default** and isolated from normal ranking and evaluation. It uses synthetic fixtures only ([data/safebite_demo.csv](data/safebite_demo.csv)) and labels every response `DEMO DATA`.

- Set `GENIE_SAFEBITE=1` to enable `GET /api/safebite/demo` (optional `?restaurant_id=R001`).
- Active suspensions are excluded in demo mode; resolved violations decay linearly from `0.25` to `0.0` over 365 days.
- Missing records return `DEMO DATA · no demo record found` and provide no assurance of safety.

## Deployment (Phase 8)

Build and run the API container:

```powershell
docker build -t twiggy-genie-api .
docker run -p 8000:8000 -e DATABASE_URL=postgresql://... twiggy-genie-api
```

Set `GENIE_MCP_HOST` to your external hostname when hosting behind a TLS reverse proxy, and configure `GENIE_API` before building the Next.js frontend.
