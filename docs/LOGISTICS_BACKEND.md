# Central logistics backend — current contract and boundaries

## Architecture

- One OrbitDine-controlled central Porter Enterprise account.
- Restaurants have no Porter API credentials.
- Each restaurant has an OrbitDine `DeliveryWallet` with available, reserved, outstanding, credit-limit and credit-used balances.
- All money is stored in integer paise. Wallet changes are immutable ledger transactions and are performed through transactional service functions.
- Delivery quote pricing is a live provider quote only if a verified provider adapter is later implemented. The current backend uses the configured rate card and marks the quote `estimated`.
- A quote is tied to the restaurant, destination coordinates and basket subtotal, expires, and can be attached to only one order.
- Order READY triggers the central provider booking attempt. The current Porter adapter intentionally fails closed and the restaurant can choose its own rider.

## Main endpoints

- `POST /api/logistics/quote/`
- `GET /api/logistics/wallet/`
- `POST /api/logistics/wallet/recharge/`
- `POST /api/logistics/wallet/recharge/verify/`
- `POST /api/logistics/wallet/credit-applications/`
- `GET /api/logistics/orders/<id>/public/`
- `POST /api/logistics/orders/<id>/ready/`
- `POST /api/logistics/orders/<id>/manual/`
- `POST /api/logistics/orders/<id>/cancel/`
- Super-admin routes under `/api/admin/logistics/` for state, pricing, rate cards, Porter configuration, central ledger top-ups, restaurant wallet adjustments/status/credit, credit decisions and COD settlement.

## Pricing

Global, city and restaurant rules support percentage, fixed and hybrid OrbitDine fees, minimum fee, and configured free-delivery threshold fields. Free-delivery promotions are currently rejected at the API until the subsidy payer and accounting treatment are implemented. `variance_tolerance_pct` and `variance_bearer` are persisted for future provider fare reconciliation. The current provider adapter cannot create a live booking or retrieve a final Porter fare.

## Wallet accounting

- Prepaid restaurant wallet is the default.
- Admin-approved credit facilities are optional and have expiry/status controls.
- Restaurant recharge uses a Razorpay order and only credits the wallet after signature verification.
- The central Porter balance is a separate ledger. Admin central top-up records are not a provider API balance synchronization.
- Failed provider attempts do not consume a restaurant advance. The manual fallback is kept distinct from a confirmed Porter booking.
- COD collections are tracked separately and reimbursement is not automatically assumed from a cash order.

## Not production-enabled yet

Porter booking, tracking webhooks, live fare re-quote/final fare, central Porter balance synchronization and Razorpay Route marketplace transfers are not enabled. Do not add credentials to the browser or mark a booking/transfer settled until the relevant provider confirms it. Obtain the Porter Enterprise API specification and Razorpay Route approval before enabling those features.
