# OrbitDine frontend/backend integration audit

Audit source archives:
- Frontend: `orbitdine-demo-tour-main`
- Backend: `zenqrmenu-main (4)`

## Executive result

The frontend is a React 19 + TypeScript + Vite/TanStack application. It contains a large working browser-demo implementation and a separate live Django API layer. The backend is Django 5 + DRF and contains the main restaurant, diner, menu, orders, payment, inventory, staff, delivery-partner, kitchen, analytics, marketing, reviews, catering, subscription and logistics domains.

The frontend archive is **not live-API mode by default**. `VITE_DEMO_MODE` defaults to the in-browser demo unless it is explicitly set to `off`. In that mode API requests are intercepted and demo responses are returned. A successful demo workflow therefore does not verify the Django API.

The backend archive contained logistics and catering source code and migrations, but those apps were not registered in `INSTALLED_APPS` or the root URL configuration. The runtime-config and email-OTP frontend calls also lacked matching backend routes. These integration gaps have been addressed in this package.

## Frontend architecture observations

- 477 TypeScript/TSX source files were found under `src/`.
- The app uses React, Vite, TanStack Router/Query, Tailwind and shared UI components.
- It has an Axios client (`src/live/api/client.ts`) and a fetch-based API client (`src/live/lib/apiClient.ts`). Both use the OrbitDine API base URL and the existing auth/session helpers.
- The owner demo installer intercepts fetch and Axios requests for the portfolio demo. It has been narrowed so real restaurant logistics requests are not captured just because server-side demo flags are enabled.
- `src/live/lib/runtimeConfig.ts` explicitly documents that `VITE_DEMO_MODE=off` is required to use the real API.
- The frontend includes customer delivery checkout, restaurant delivery-wallet screens, a super-admin logistics console, catering, subscription management, and the legacy restaurant-owned delivery-partner workflow.

## API domain coverage

The contract inventory in `common/tests/test_frontend_contract.py` lists the website's expected URL/method combinations. The major domains are:

| Domain | Backend status in this package | Notes |
|---|---|---|
| Owner auth and restaurant profile | Implemented | Restaurant email and phone are mandatory and format-validated. The source has no separate restaurant verification state/workflow; see open decision below. |
| Diner auth, profile, addresses and orders | Implemented | Email OTP request/verify routes are now exposed. |
| Restaurant discovery, menu, categories, items, tables and QR | Implemented | Existing route family retained. |
| Orders, kitchen display and notifications | Implemented | Subscription feature/usage checks are enforced at order creation and relevant feature endpoints. |
| Restaurant/branch payments, receipts, refunds and reconciliation | Existing backend retained | Requires real platform/restaurant Razorpay credentials and provider-side configuration. |
| Subscription plans and usage | Implemented | One-time Pro trial, monthly/annual checkout, annual charge at 10 monthly instalments for 12 months' access, downgrade scheduling, manual renewal and verified payment activation. |
| Inventory and recipes | Implemented | Feature gates are enforced on inventory/recipe write paths. |
| Staff, attendance, shifts and breaks | Implemented | Staff capacity is enforced at creation. |
| Legacy delivery partners | Implemented | Kept alongside the centralized logistics module. |
| Catering | Registered and routed | Pro feature gate remains in place. |
| Central logistics and restaurant delivery wallets | Registered and routed | Quote, wallet, recharge, credit, admin pricing, rate cards, tracking, COD and audit endpoints are exposed. Porter booking remains fail-closed pending the official provider API contract. |
| Runtime demo flags | Implemented | Public read-only endpoint; values are controlled in Django admin. |
| Marketing, reviews and analytics | Existing backend retained | See endpoint contract test for individual routes. |

## Integration corrections made

1. Registered `logistics` and `catering` in Django settings and included both URL modules in the root URL configuration.
2. Added `GET /api/public/runtime-config/` for the frontend's runtime demo switch.
3. Added customer email OTP request and verify endpoints matching the frontend's `request-otp` and `verify-otp` calls. Verification is one-time, rate-limited, attempt-limited and transactionally locked. Pickup and delivery orders require a verified customer account email and contact phone, and verified customer handover OTP before completion.
4. Completed subscription-center request/response support for the current frontend contract, including annual billing and server-side Razorpay signature verification.
5. Corrected subscription usage response so `storage` is numeric as expected by the frontend.
6. Connected the frontend's live subscription checkout to Razorpay Checkout and server-side verification. Automatic renewal remains disabled until recurring-mandate support is approved and integrated.
7. Aligned the central logistics quote request with the backend's coordinate-based quote calculation.
8. Bound a delivery quote to its destination coordinates and basket subtotal; the order API rejects stale, reused, mismatched-address or mismatched-basket quotes.
9. Connected a validated delivery quote to the order and its logistics job. The READY status hook now triggers the booking attempt. A manually delivered order is marked delivered when the restaurant completes it.
10. Added a real-mode Razorpay checkout flow for restaurant delivery-wallet recharge. The wallet is credited only after server-side signature verification.
11. Fixed demo interception so real users' logistics requests are not automatically sent to the browser demo merely because demo features are enabled.
12. Updated default CORS/CSRF/API host settings and examples for `orbitdine.com` / `api.orbitdine.com`.
13. Fixed a literal escaped-newline syntax error in `payments/services.py`.
14. Added quote destination and central fare-variance tolerance migrations.

## Important production blockers

These are intentionally not faked by the backend:

- **Porter Enterprise API:** the uploaded source does not include a verified Porter API contract. The adapter currently fails closed, so a live Porter booking is not made. The quote path uses an approved-configurable rate-card estimate and labels it as estimated. A READY-stage booking attempt will report the provider integration unavailable and expose the restaurant's own-rider fallback.
- **Central Porter wallet:** top-ups are recorded in OrbitDine's internal ledger after an administrator has funded the external Porter account. There is no verified Porter balance API/synchronization in the supplied source.
- **Razorpay Route / marketplace split settlement:** transfer and settlement actions deliberately return 503 until Route onboarding, linked accounts, transfer/refund rules and webhook verification are configured. A normal Razorpay payment order is not proof of a marketplace split or bank settlement.
- **Automatic subscription renewal:** the UI disables this in live mode. It requires an approved recurring mandate and webhook lifecycle. Manual renewals work through verified Razorpay Checkout.
- **COD collection:** the backend records admin-entered collections/settlements; it does not have a verified Porter cash-collection feed.
- **Free delivery promotions:** backend rejects subsidized free-delivery rules until the subsidy payer and accounting allocation are explicitly configured.

## Open business-rule decision

The source requires restaurant email and phone but has no explicit `verified/pending/rejected` restaurant state or admin verification workflow. I have not assumed `is_active` means verified. Confirm whether restaurant verification should be manual admin approval or email/phone OTP before adding a gate that blocks pickup/delivery for unverified restaurants. This is separate from the customer handover OTP, which is now mandatory for pickup/delivery completion.

## Validation performed in this environment

- Python `compileall` passed for the backend source.
- TypeScript transpile/syntax parsing passed for all 477 frontend TS/TSX files.
- A full Vite build and Django test suite could not be executed in this environment because frontend `node_modules` were not present and the Python environment did not have Django installed; package installation was blocked by unavailable network access.
- The backend includes `common/tests/test_frontend_contract.py`, which resolves and exercises the frontend URL/method inventory, plus logistics and subscription tests. Run these after installing requirements in a normal development environment.

## Live-mode configuration

For a real frontend build, copy `.env.live.example` to `.env.production` and set:

```dotenv
VITE_API_BASE_URL=https://api.orbitdine.com
VITE_DEMO_MODE=off
```

Without `VITE_DEMO_MODE=off`, the portfolio browser demo is intentionally used instead of Django. The Django `RuntimeConfig` admin switches are read only when the frontend is built in live mode.
