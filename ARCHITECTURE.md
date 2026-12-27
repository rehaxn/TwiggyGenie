# Twiggy Genie architecture

## Local components

The terminal parses English requests and uses one local profile. The FastAPI service handles authenticated accounts, catalogue queries, carts and simulated orders. Both call the pure recommendation code in src/genie/core/rules.py. The terminal and API databases are separate.

| Module | Responsibility |
|---|---|
| api.py | Configure the engine, apply Alembic revisions, seed the catalogue and mount routes |
| storage.py | Validate JSON, persist the snapshot, manage terminal settings |
| auth.py | Validate profiles, hash passwords with scrypt and resolve expiring opaque bearer tokens by digest |
| catalog_api.py | Filter by profile, rank dishes and return typed search and menu results |
| commerce.py | Enforce eligibility on mutations, serialize checkout and calculate order state |

## State and trust boundaries

The API supports PostgreSQL through psycopg and SQLite for local development. A dedicated database is required. Startup treats supplied JSON as authoritative for restaurant and dish records. It validates the snapshot before replacing changed catalogue rows. Each process reads the snapshot into memory until restart. Restart all workers together after catalogue changes.

The authenticated user ID comes from the token. Carts use that ID as their primary key. Orders and sessions reference the user. Catalogue descriptions are untrusted and omitted from search and menu responses. An assistant cannot override prices or submit its own cart total.

An account has one cart at one restaurant. The server sums all line totals and uses the slowest dish ETA, assuming parallel preparation. After a profile change, a blocked cart stays visible for removals. Adding items, previewing or checking out requires revalidation.

## Checkout transaction

1. Lock the user's cart for writes. PostgreSQL locks the user and cart rows. SQLite serializes writers.
2. Preview recalculates the cart, generates a random ID and stores its digest, expiry, confirmation stage and a fingerprint of the profile and cart summary. Another preview replaces the previous ID.
3. Placement requires explicit confirmation and a matching unexpired ID. Recheck eligibility and the fingerprint. Cart edits and profile updates invalidate the proof even if reverted.
4. For totals above ₹2,000, rotate the proof and wait for a separate second confirmation. The client must obtain an actual second yes from the user.
5. Insert the order snapshot and clear the cart in one transaction. Concurrent attempts cannot consume the same proof twice.

The simulator computes PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY and DELIVERED from elapsed time at 30-second intervals. Cancellation is terminal and allowed only during the first two stages. Reading status after a restart uses the original timestamp.

## MCP transport

The official Python SDK handles stateless Streamable HTTP at /mcp. Every HTTP request must present a valid bearer token, including initialization and tool discovery. The ASGI handler stores the authenticated account ID on that request only. The tool adapters use the same catalogue and commerce functions as the REST API, running synchronous database calls in a worker thread. No tool takes an account ID. The SDK publishes Pydantic input and output schemas for all eight tools.

POST /api/eval/token creates a fresh simulated account without password login. The token uses the same digest storage and expiry checks as normal sessions. Evaluation accounts persist after expiry, so use a dedicated demo database and plan cleanup before public deployment.

The agent must collect actual user consent before calling place_order. The server enforces the confirmation ID and the second challenge above ₹2,000. It cannot observe a conversation in an external client. Live payments and external restaurant calls are outside the current service.

## Web chat

Next.js forwards /api requests to the FastAPI server. The authenticated POST /api/chat endpoint accepts a text turn and returns newline-delimited JSON events. Tool events report names, elapsed time and success. The agent assembles its response after the tools run, then the endpoint streams it in text chunks. The final event reports pending consent and the last order ID. Confirmation secrets stay on the server.

The server caches up to 256 conversations per process, keyed by token digest. A profile change or 30 minutes of inactivity resets conversational memory. Use one worker for this demo. A multi-worker deployment needs sticky routing or a shared conversation store. Cart and order records remain in SQL. The browser updates its sidebar from authenticated reads after each turn and polls nonterminal orders every five seconds.

## Conversational client

The terminal client uses REST for account bootstrap and MCP for catalogue, cart and order operations. Each Agent owns one authenticated session, a turn lock, recommendation choices, cart restrictions, a pending confirmation and the most recent order ID. It consumes pending consent at the start of each turn. Only the exact affirmative branch can present a stored proof. Cancellation has its own explicit confirmation.

The local interpreter classifies the action. An optional model can propose typed search filters from the current food request. It receives no tool output, bearer token, confirmation ID or conversation history. Failures fall back to the local parse. Tool traces contain operation names, elapsed time and success flags. A swap validates the entire replacement cart inside one transaction before changing the saved state.
