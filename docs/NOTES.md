# Phase 1 decisions

The local CLI is a testable slice of the assignment. The parser and storage adapter pass plain records to a pure recommendation function. This keeps terminal state out of the eligibility checks. SQLite stores a single profile and a validated catalogue snapshot. A changed snapshot replaces catalogue rows in one transaction.

## Dataset observations

The JSON snapshot contains 120 restaurants across Bengaluru, Mumbai, Delhi, Hyderabad, Chennai and Pune. Nine are closed. Of 3,000 dishes, 2,032 are veg, 193 egg and 775 nonveg. The 430 spice-level-zero records are valid inputs despite the README's stated minimum of one. There are 40 sample cases, including repeated wording with distinct profiles. Preserve each record for later evaluations.

The catalogue has dish and restaurant ratings but no rating counts, reviews, full ingredients or enforcement records. Rank by the dish rating, estimated time, total and spice fit as described in the guide. An empty allergen list describes the supplied labels only. The optional safety demo stays separate.

## Assumptions

- Under ₹200 includes ₹200. A quantity edit reevaluates the selected dish at the new total. The CLI handles one selected dish at a time and excludes fees.
- Treat is_open as authoritative for this snapshot. No live clock or traffic feed is used.
- City-only estimates use the mean coordinates of all restaurants in that city. Travel minutes are rounded up from straight-line distance at 20 km/h. No delivery radius is assumed.
- Requests are parsed by an English grammar. For generic breakfast, lunch and dinner queries, skip restaurants categorized as Desserts. Specific food requests take precedence. This heuristic cannot determine actual meal availability. Spice 4 or 5 counts as spicy.
- The CLI does not implement authentication, the remote tool contract, order confirmation or the web agent. Its tests do not measure the assignment's end-to-end success rate.

## Phase 2 decisions

The service uses opaque bearer tokens so it can look up expiry and account ownership directly in SQL. Its default budget is ₹500. A cart stays at one restaurant so a single delivery estimate and order state are meaningful. The order simulator advances by elapsed time without a worker process. See [architecture](../ARCHITECTURE.md) and the [API walkthrough](COMMERCE.md).

The concurrency check submits the same confirmation twice and expects one success and one conflict. It then creates a new app against the same database to verify order persistence and cancellation after login.

## Phase 3 verification

MCP Inspector CLI 2.21.0 listed the tools and called view_cart over loopback HTTP. The Python SDK 1.30.0 negotiated protocol 2025-11-25 and exercised all eight tools on a temporary SQLite database. A Bengaluru veg profile excluding peanut found Mysore Masala Dosa (Regular) at ₹272 with a 19-minute estimate. The client previewed the cart, simulated consent, tracked the placed order and cancelled it.

To repeat the optional Inspector check with Node installed, run from the project root.

```powershell
npm.cmd install --prefix .venv/inspector --ignore-scripts --no-audit --no-fund @modelcontextprotocol/inspector@2.21.0
.\.venv\Scripts\python scripts/check_mcp.py --inspector .venv/inspector/node_modules/@modelcontextprotocol/inspector/clients/cli/build/index.js
```

These are transport and commerce checks. The assignment's natural-language task evaluation requires the agent planned for Phase 4.
