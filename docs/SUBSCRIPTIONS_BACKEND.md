# Subscription backend contract

## Current catalog

The `seed_plans` management command creates the current Starter, Growth and Pro catalog and does not overwrite admin-edited prices. The current defaults are ₹999, ₹2,499 and ₹4,999 per month. Limits and entitlements are stored on the Plan rows and enforced server-side.

New restaurants receive a one-time 14-day Pro trial. The trial is recorded in `SubscriptionBillingProfile` and cannot be started again after use. When the trial expires, `active_plan()` falls back to the Free plan and paid-only features remain blocked.

## Billing

- Monthly: one monthly plan price for one month of access.
- Annual: charge ten monthly prices and grant twelve months of access.
- Paid plan changes create a Razorpay order. The plan activates only after the backend verifies the Razorpay signature.
- Downgrades are scheduled; no immediate downgrade or silent charge occurs.
- Manual renewal is available. A scheduled downgrade is used for renewal after the current paid period expires.
- Automatic renewal is not enabled until a Razorpay recurring mandate and webhook flow are approved and implemented.

## Frontend endpoints

- `GET /subscription/api/plans/`
- `GET /subscription/api/current/`
- `GET /subscription/api/usage/`
- `GET /subscription/api/invoices/`
- `POST /subscription/api/upgrade/` (also retains `/create/`)
- `POST /subscription/api/verify/`
- `POST /subscription/api/trial/`
- `POST /subscription/api/downgrade/`
- `POST /subscription/api/renew/`
- `POST /subscription/api/renewal-settings/`
- `POST /subscription/api/cancel/`

## Accounting and security notes

Razorpay order creation, payment completion and bank settlement are distinct. The current subscription purchase flow verifies payment signatures server-side; it does not imply recurring mandate authorization. Never treat a client-side checkout callback as proof of payment without server verification.
