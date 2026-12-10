# OrbitDine Django backend

This backend is part of the integrated OrbitDine package. See the repository-root `README.md` for full setup instructions and `docs/FRONTEND_BACKEND_AUDIT.md` for the source audit.

## Apps

Includes owner accounts, restaurants/branches, menu/QR, diners, subscriptions, orders, payments, coupons, inventory/recipes, staff, legacy delivery partners, kitchen, notifications, reviews, marketing, analytics, centralized logistics/delivery wallets, and catering.

## Setup

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
# Load values from .env into the process environment.
python manage.py migrate
python manage.py seed_plans
python manage.py createsuperuser
python manage.py runserver
```

Use PostgreSQL in production. Never commit `.env` or provider credentials.

## Tests

```bash
python manage.py test --settings=config.settings_test
```

## Provider boundaries

Porter booking and tracking remain disabled until the official Porter Enterprise API contract is supplied and verified. Razorpay Route marketplace transfers and automatic recurring subscription mandates are also not enabled. The code fails closed rather than simulating provider success. See `docs/LOGISTICS_BACKEND.md` and `docs/SUBSCRIPTIONS_BACKEND.md`.


### Local media storage troubleshooting

For local development, set `DEBUG=True` and `USE_S3_STORAGE=False` in `backend/.env`. Uploaded logos and cover images will be written under `backend/media/` and served by Django during development. For production, set `DEBUG=False`, `USE_S3_STORAGE=True`, and provide the correct S3-compatible bucket, endpoint (if required), region, and credentials. Do not use a production storage endpoint for local development unless you have verified that its hostname resolves and the bucket is reachable.
