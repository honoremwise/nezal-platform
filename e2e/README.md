# End-to-end tests

A real browser (Playwright, Chromium) against the whole platform, signing in the way people do: password, then
the code emailed to Mailpit. GitHub runs them on every push (`.github/workflows/e2e.yml`).

On your machine, with the platform running locally (`NEZAL_DOMAIN=localhost`):

```sh
docker compose up -d --build
docker compose exec identity python -m app.cli seed-demo     # prints the demo password
docker compose exec hr-api python -m app.cli seed-demo
cd e2e
npm install
npx playwright install chromium
DEMO_PASSWORD='<the password printed above>' npx playwright test
```

The tests use the demo company Umuco Consulting. They make a payroll for last month and approve it, so run them
against a local or staging copy only, never production.
