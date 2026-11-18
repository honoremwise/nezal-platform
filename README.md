# Nezal platform

Shared services for the Nezal products: the identity service (one sign-in for every product), the gateway that gives each product its subdomain, and the RabbitMQ event bus. Products (WMS + POS, HRM, core banking) live in their own repositories and plug into these services.

See [docs/decisions.md](docs/decisions.md) for why things are the way they are.

## Run it locally

Needs Docker with Compose.

```bash
cp .env.example .env      # then set IDENTITY_SECRET_KEY and the passwords
docker compose up -d --build
docker compose ps         # all services should be running
```

Then open:

| Address | What |
| --- | --- |
| http://account.localhost | Nezal sign-in: create a business account, sign in, forgot password |
| http://mail.localhost | Mailpit: the sign-in codes and reset links land here |
| http://mq.localhost | RabbitMQ management (user and password from `.env`) |

`*.localhost` points at your own machine in modern browsers, so nothing needs to change in `/etc/hosts`.

## Try the sign-in

1. Open http://account.localhost and choose **Create a business account**.
2. Fill in the form; you become the owner of a new business.
3. Open http://mail.localhost, copy the 6-digit code and enter it.
4. You are signed in. Sign out and sign in again to see the code step; tick **Trust this device** to skip it for 30 days.

## Identity service

`services/identity` (FastAPI, PostgreSQL, Jinja pages):

| Path | Page |
| --- | --- |
| `/login` | Sign in with email and password |
| `/verify` | Enter the emailed 6-digit code |
| `/signup` | Create a business account (you become its owner) |
| `/forgot-password`, `/reset-password` | Reset a password by emailed link |
| `/choose-organization` | Pick a business when you belong to several |
| `/lang/<en,rw,fr,sw>` | Switch the interface language |

Rules: passwords at least 12 characters (Argon2); 5 wrong passwords lock the account for 15 minutes; codes expire after 10 minutes and allow 5 tries; reset links work once within 30 minutes and sign the person out everywhere; every form is protected against cross-site requests.

Tests: `cd services/identity && pip install -r requirements-dev.txt && pytest`. CI also checks that the database migration matches the models on PostgreSQL.
