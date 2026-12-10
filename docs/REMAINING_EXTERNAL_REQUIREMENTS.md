# Remaining external requirements before production activation

The source integration can be completed only when the relevant provider contracts and account approvals are available. These are not code-only gaps and must not be simulated.

## Porter Enterprise

Obtain from Porter:

- Official Enterprise API documentation and OrbitDine's approved client credentials.
- Authentication/token lifecycle and sandbox/production base URLs.
- Serviceability and vehicle-category rules.
- Live fare quote endpoint, quote expiry and fare guarantee semantics.
- Booking create/cancel APIs and idempotency contract.
- Driver assignment, status tracking and webhook signature specification.
- Final fare, cancellation fee and failed-booking behavior.
- Central prepaid wallet balance/low-balance API or a documented manual reconciliation process.

Only after those are verified should `funding_check` / the provider adapter be replaced with live calls. Keep secrets server-side. Do not set the provider to enabled until end-to-end sandbox tests pass.

## Razorpay Route / marketplace settlement

Obtain platform eligibility and Route approval, then configure:

- Restaurant linked-account onboarding and KYC.
- Split allocation for food proceeds, provider fare and OrbitDine delivery fee.
- Transfer timing, reversals, refunds, chargebacks and failed transfers.
- Webhook verification and idempotent transfer reconciliation.
- COD collection ownership and settlement evidence.
- Tax/GST treatment for the provider fare and OrbitDine service fee.

The current app intentionally does not create a transfer or label it settled without this integration.

## Razorpay recurring subscription mandates

Automatic subscription renewal requires recurring mandate product approval, mandate authorization, payment webhooks, retry/failure handling, cancellation and reconciliation. Manual subscription renewal through Checkout remains available.

## Deployment secrets and infrastructure

Set production `SECRET_KEY`, PostgreSQL `DATABASE_URL`, S3 credentials, email SMTP credentials, OrbitDine platform Razorpay keys, `ALLOWED_HOSTS`, CORS/CSRF origins and verified sender identity. Keep these values out of frontend `.env` files and source control.

## Customer handover OTP delivery

Pickup and delivery completion is blocked until the customer handover OTP is verified. Production email delivery therefore requires a verified sender and working SMTP credentials. Confirm email deliverability and retry/rate-limit behavior before launch.
