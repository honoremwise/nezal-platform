# Nezal platform

Shared services for the Nezal products: single sign-on, the gateway that gives each product its subdomain, and the RabbitMQ event bus. Products (WMS + POS, HRM, core banking) live in their own repositories and plug into these services.

See [docs/decisions.md](docs/decisions.md) for why things are the way they are.

## Run it locally

Needs Docker with Compose.

```bash
cp .env.example .env      # then change the passwords in .env
docker compose up -d
docker compose ps         # all services should be running
```

Then open:

| Address | What |
| --- | --- |
| http://account.localhost/admin | Keycloak administration (user and password from `.env`) |
| http://account.localhost/realms/nezal/account | A user's own account page in the `nezal` realm |
| http://mq.localhost | RabbitMQ management (user and password from `.env`) |

`*.localhost` points at your own machine in modern browsers, so nothing needs to change in `/etc/hosts`.

## What is in the `nezal` realm

- Organizations switched on: each customer business is an organization.
- Login pages in English, Kinyarwanda, French and Kiswahili (Kinyarwanda texts still to be added).
- One client, `pos-web`, for the WMS + POS web app at `http://pos.localhost`.
- A realm role `platform-owner` for Nezal staff.

The realm is imported from `identity/realm/nezal-realm.json` on the first start only. To re-import after changing it: `docker compose down -v` (this deletes local data) and start again.
