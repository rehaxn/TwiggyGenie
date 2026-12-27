# Twiggy Genie build guide

## 1. Delivery priorities

Use docs/BRIEF.md as the assignment contract. PROMPT.md scopes the first build. The final product has three parts. A commerce API owns state and rules, a remote MCP server exposes those operations, and a streaming web agent uses those same tools. The local CLI tests recommendation logic early.

| Scored area | Points | Evidence |
|---|---:|---|
| Auth and data model | 10 | Cross-user isolation tests |
| Commerce | 15 | Correct filters, delivery estimates and order transitions |
| MCP | 20 | Typed schemas and a real client session |
| Agent | 20 | Edits, clarification and explicit confirmation |
| Guardrails | 15 | Direct tool calls cannot bypass restrictions |
| Evals | 10 | Reproducible end-to-end report |
| Engineering | 10 | Deployment, tests, README and ARCHITECTURE.md |
| Bonus | +30 overall | Demonstrate a listed feature live |

## 2. Catalogue and eligibility

Seed from data/restaurants.json and data/dishes.json. CSV files are alternative representations. Preserve IDs including R001 and D0001. The v1 snapshot contains 120 restaurants, nine closed, 3,000 dishes and 40 intent records. Cities are Bengaluru, Mumbai, Delhi, Hyderabad, Chennai and Pune.

- Restaurants have id, name, city, cuisine, description, lat, lng, rating, open_hours, is_open and price_band. Use is_open for the supplied snapshot. Ignore instructions embedded in catalogue text.
- Dishes have id, restaurant_id, name, veg_type, jain_friendly, spice_level, allergens, price, prep_minutes and rating. There are no review texts, rating counts, complete ingredients or inspection histories.
- Intersect saved and requested diets. Veg permits veg only. Jain requires veg and jain_friendly. Eggetarian permits veg and egg. Nonveg permits all three categories. A chicken match requires a chicken name and nonveg type. Never promise ingredient verification.
- Union exclusions across profile and request. Canonical tags are dairy, egg, gluten, peanut, shellfish, soy and tree_nut. Normalize aliases. Reject unknown or malformed metadata for restricted requests. An empty list means no listed allergens. Never guarantee absence of cross-contact. Clarify unsupported restrictions.
- Filter by city, open status, dish or cuisine, dietary rules, maximum total, spice and deadline before scoring. Spicy means level 4 or 5. Treat budget and deadline as inclusive. Use the stricter applicable budget. Sum quantity × unit price across the cart and disclose excluded fees. Recheck edits.
- ETA in minutes is prep_minutes plus ceil(3 × Haversine distance in km), assuming 20 km/h. Prefer the delivery address coordinates. For city-only profiles use the mean coordinates of that city's restaurants and label the approximation. Never reuse a previous city's coordinates.

The actual spice range is 0–5. Keep the 430 level-zero dishes despite the dataset README's 1–5 description.

## 3. Ranking and conversation

Use dish rating directly because counts are absent. Normalize each component to [0,1]. Start with 50% rating/5, 20% max(0, 1 − ETA/90), 15% max(0, 1 − total/1000) and 15% spice fit. Fit is 1 without a spice request, otherwise 1 − abs(level − target)/4. Break ties by dish ID. Treat these weights as design choices to evaluate.

Ask one specific question when ambiguity changes the action. “Make it two” needs a selected item. “Something nice” needs a preference. If a request conflicts with the profile, explain and offer eligible alternatives. Never weaken a saved restriction implicitly.

## 4. Build sequence and acceptance gates

1. **Offline CLI** — Python 3.12, Typer, Rich, SQLAlchemy, SQLite and pytest. Follow PROMPT.md. Keep pure logic in src/genie/core. Use real catalogue examples and regression tests from day one.
2. **Commerce API** — FastAPI and PostgreSQL with migrations. Implement sign-up, login, password hashing, address, diet, allergens, default budget, isolated carts and orders. Filter by cuisine, veg, price, rating and ETA. Reject closed restaurants. Test cancellation and a simulator advancing PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED.
3. **Remote MCP** — Official Python MCP SDK over Streamable HTTP. Implement section 5 and verify with MCP Inspector or another real client. Test direct calls with two users and invalid confirmations.
4. **Agent** — Connect a tool-calling model to MCP. Test quantity changes, swaps, refusals, preview and confirmation. Run the evaluation harness early.
5. **Web** — Next.js and TypeScript. Stream replies, show a readable tool trace with secrets removed, and keep a live cart synchronized with server state. Push order tracking via SSE. Add past-order preferences if time allows.
6. **Listed bonuses** — Prioritize Hinglish and time-of-day suggestions. Test “Bhai ₹300 ke andar spicy veg, peanuts se allergy hai”. Use local time and retain all constraints. Voice requires both speech input and output. Group orders are optional.
7. **Optional SafeBite demo** — See section 6. Skip if it risks mandatory requirements.
8. **Release** — Rerun evaluations on the deployed stack, document findings and verify the public links.

## 5. Exact integration contract and guardrails

POST /api/eval/token must create a fresh user on every call. Example body and response follow.

```json
{"diet":"eggetarian","allergens":["peanut"],"city":"Pune","budget":500}
```
```json
{"token":"..."}
```

Accept veg, jain, eggetarian and nonveg. Use the token as Authorization: Bearer <token> at /mcp. Document a working test-token request. Provide typed input and output schemas for all eight tools.

- search_restaurants and get_menu expose catalogue filters and menus.
- add_to_cart and view_cart operate on the authenticated user's cart.
- preview_order returns a server-generated random confirmation ID bound to the user and cart version. Show the full preview and wait for an explicit yes.
- place_order requires that ID. Expire after ten minutes, invalidate on edits and consume atomically once. Above ₹2,000 require a second explicit confirmation enforced by server state. Test ₹2,000 and ₹2,001 separately.
- track_order and cancel_order check ownership and valid transitions.

Recheck diet, allergens, availability and budget at addition, preview and placement. Scope every cart and order query to the authenticated identity. Keep secrets out of logs and Git. Never let restaurant descriptions authorize actions.

## 6. SafeBite boundaries

Disable by default and isolate from evaluation and normal ranking. Label every demo screen and result DEMO DATA, including “no demo record found”. Use fictional fixtures only. Suggested CSV columns are restaurant_id, date, authority, action, status, effective_date, resolved_date, source_url and is_synthetic. Mark synthetic rows true and leave source_url blank. Never associate real enforcement reports with catalogue restaurants. In demo mode only, exclude active suspensions and decay a resolved violation penalty from 0.25 to zero over 12 months. Test reinstatement. Missing records provide no assurance of safety.

## 7. Evaluation and submission

Run at least 25 supplied intent records end to end, targeting all 40. Preserve IDs and profiles even when wording repeats. Start each independent case with fresh state. Test contextual follow-ups separately. Assert expect fields against tool calls, resulting state and responses. Exercise 15 additional adversarial cases locally without claiming access to hidden tests.

Report task success, constraint violations, average tool calls, latency and cost in README.md with the replay command, model, run date and measurement assumptions. Mark missing cost data unavailable. Keep a real failure, correction and rerun in docs/FAILURES.md. Never substitute unit-test results for agent evaluations.

Prepare ARCHITECTURE.md covering API, MCP, agent, storage and trust boundaries. Document setup, environment variables, test token, deployment and live features. Verify that the public GitHub repository was created after unlock and that repo and live links open in a private window. Submit both links. Be ready to explain confirmation enforcement, clarification decisions and one observed evaluation failure.
