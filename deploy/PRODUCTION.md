# Putting Nezal online

What must be true before real companies use it, in order. Each step says how to check it.

## 1. Server and DNS

- One Linux server (start: 4 CPU, 8 GB RAM, 80 GB SSD) with Docker, a fixed public IP, ports 80 and 443 open.
- DNS at your domain registrar, for `nezal.com` (use your domain):

| Name | Type | Value |
|---|---|---|
| `nezal.com` and `www.nezal.com` | A | the server's IP (the public page) |
| `account.nezal.com` | A | the server's IP |
| `*.nezal.com` | A | the server's IP (covers `hr.kasha.nezal.com`, `pos.kasha.nezal.com`...) |

Check: `nslookup hr.anything.nezal.com` answers the server's IP.

## 2. Settings (`.env`, never committed)

Copy `.env.example` to `.env` and fill **every** secret with a new random value (`openssl rand -hex 32`);
never reuse the local ones. Then add:

```
NEZAL_DOMAIN=nezal.com
NEZAL_ACME_EMAIL=ops@nezal.com          # Let's Encrypt writes here about certificates
NEZAL_INTERNAL_KEY=<openssl rand -hex 32>
SMTP_HOST=<your email provider>          # e.g. the provider's SMTP host, port 587
SMTP_PORT=587
SMTP_USER=<provider user>
SMTP_PASSWORD=<provider password or API key>
MAIL_FROM=Nezal <no-reply@nezal.com>
```

## 3. Email that arrives (not in spam)

Pick a transactional email provider and verify `nezal.com` with it. It gives you DNS records to add:

- **SPF** (TXT on `nezal.com`): the provider's `include:` value, e.g. `v=spf1 include:<provider> ~all`
- **DKIM** (TXT or CNAME, name given by the provider)
- **DMARC** (TXT on `_dmarc.nezal.com`): start with `v=DMARC1; p=none; rua=mailto:dmarc@nezal.com`,
  move to `p=quarantine` after a few weeks of clean reports.

Check: send yourself a sign-in code; in the received email, "Show original" says SPF, DKIM and DMARC: PASS.

## 4. Start

```
docker compose -f compose.yml -f compose.production.yml up -d --build
```

HTTPS certificates are fetched automatically: `account.` at start, each company's address the first time it is
opened (Nezal confirms the company exists first). Mailpit and the RabbitMQ screen are not published.

Check: `https://account.nezal.com` opens with a padlock; `curl -I https://account.nezal.com` shows
`strict-transport-security`; `https://account.nezal.com/internal/calendar` answers 404; `https://pos.<company>.nezal.com/api/docs` answers 404.

## 5. Backups, and one restore drill before launch

Backups run every night (`backup` service, `deploy/backup.sh`); copy them off the server (another region or
provider). Once before launch, and then every month:

```
docker compose run --rm --no-deps --entrypoint sh backup -c "/deploy/restore-test.sh"
```

It restores the latest backup of each database into a scratch database, checks it, and drops it. CI does the
same on every change. For a real restore, follow `deploy/restore.sh` (it says what it does before doing it).

## 6. Load test (on a test company, before launch)

`deploy/loadtest/k6.js` simulates up to 50 tills at once (prices only, no sales). Target: under 1% errors,
95% of answers within 0.8 s. Run it from another machine, not the server.

## 7. Still to decide with professionals

- **RRA (decided 29 Nov 2026):**
  - **POS:** connect to RRA's EBM later; Nezal will request the integration from RRA. Until then POS receipts
    are the shop's own records, not certified EBM receipts.
  - **HR: no RRA connection (on hold).** Payroll only shows the tax amounts (PAYE, pension, maternity, occupational
    hazards, CBHI) on each payroll, payslip and export file; companies declare and pay them themselves.
  - Still to confirm with an accountant: the payroll rates for the coming year.
- **Security review:** an outside penetration test before the first paying customers.

## Security notes (what is already in place)

- Every service refuses to start without a secret key of at least 32 characters.
- Sign-in: password plus an emailed code, with limited attempts and a lock-out; sessions in signed, http-only, secure cookies; every
  change needs the CSRF header.
- Each company's data is separated by the database itself (row-level security), not only by the code.
- Receipts, credit notes and desk messages cannot be changed (database permissions).
- The calendar's internal address answers only inside the platform and only with the platform key.
- API descriptions (`/api/docs`) are off in production.
- Uploaded files: type checked by content, size limits, never run, served with `nosniff`.
