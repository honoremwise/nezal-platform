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

### How products sign people in (OpenID Connect)

Each business has a short name, and each application it subscribes to has its own address:
`pos.kasha.nezal.com`, `hr.kasha.nezal.com` (locally `pos.kasha.localhost`).

1. The product sends the person to `/authorize` with its `client_id`, its return address and a PKCE challenge.
2. The identity service checks they are signed in (sign-in page first if not), that they belong to the business in the return address, and that the business subscribes to that product.
3. It sends them back with a one-time code (60 seconds), which the product exchanges at `/token` for:
   - an access token (15 minutes) with `org`, `org_slug`, `role`, `apps`, `name`, `email`, `locale`;
   - an ID token.
4. The product checks tokens with the public key at `/jwks.json`, without calling the identity service on each request.

| Path | Purpose |
| --- | --- |
| `/.well-known/openid-configuration` | Discovery document |
| `/authorize`, `/token`, `/userinfo` | Sign-in flow |
| `/jwks.json` | Public key for checking tokens |

Product clients and their allowed return addresses are listed in `services/identity/app/catalog.py` (`pos-web`, `hr-web`). The signing key is created on first start in the `identity-keys` volume.

Rules: passwords at least 12 characters (Argon2); 5 wrong passwords lock the account for 15 minutes; codes expire after 10 minutes and allow 5 tries; reset links work once within 30 minutes and sign the person out everywhere; every form is protected against cross-site requests.

Tests: `cd services/identity && pip install -r requirements-dev.txt && pytest`. CI also checks that the database migration matches the models on PostgreSQL.
