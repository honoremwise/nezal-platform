# Decisions

Short records of the choices that shape every Nezal product. Newest last.

## 1. Microservices on one platform (18 Nov 2026)
Each product is its own service with its own database and stack: WMS + POS (FastAPI + Angular), HRM (Spring Boot + React), core banking and microfinance (Node.js + Next.js). Products share only login tokens, organization and user ids, APIs and events. No product reads another's tables.

## 2. Our own identity service, not Keycloak (18 Nov 2026, replaces an earlier Keycloak choice the same day)
One sign-in for all products, built by us in FastAPI (`services/identity`) so the pages look and read exactly as Nezal wants. No cryptography is written by hand: Argon2 for passwords, HMAC-SHA256 for codes and tokens, signed cookies from itsdangerous. Products will trust its tokens through OpenID Connect (next step), so Java and Node.js products need no custom code.

## 3. Tenants are organizations in the identity service (18 Nov 2026)
A customer business is an organization; people join it through memberships (owner, admin, member). Its id will travel in the token; every product stores it on every row and enforces separation itself (PostgreSQL row-level security). A user can belong to several organizations and picks one after signing in.

## 4. One domain, a subdomain per product (18 Nov 2026)
`account.<domain>` for login, `pos.<domain>`, `hr.<domain>`, `bank.<domain>` for products. Caddy routes them; each product serves its web app and `/api` on its own subdomain.

## 5. RabbitMQ for events between products (18 Nov 2026)
Products write events to an outbox in the same transaction as the change, then publish to RabbitMQ. Consumers ignore duplicates by event id.

## 6. Four interface languages from the start (18 Nov 2026)
English, Kinyarwanda, French and Kiswahili in every product and on the login pages. Texts live in one file per language (`services/identity/app/locales`); a missing text falls back to English. All four are written; the Kinyarwanda and Kiswahili texts are first drafts to be checked by native speakers.

## 7. Order of work (18 Nov 2026)
Single sign-on first, then WMS + POS, then HRM (attendance from fingerprint devices; fingerprint templates stay on the devices), then core banking once licensing is clear.

## 8. Two-step sign-in by emailed code (18 Nov 2026)
After the password, a 6-digit code goes to the user's email (10 minutes, 5 tries, a new one after 45 seconds). Locally every email lands in Mailpit. A device can be trusted for 30 days. SMS or an authenticator app can be added later.

## 9. Each application is subscribed to on its own (18 Nov 2026)
Nezal is sold as SaaS. A business can use one application or several: WMS + POS, HR, service desk, asset management, procurement, core banking, and later ones. So:
- The identity service keeps the list of applications and, per organization, which ones it subscribes to (plan, status, dates). Billing follows the same list.
- The sign-in token names the applications the organization may use; each application refuses an organization that is not subscribed, and the home page shows only the subscribed ones.
- Every application works on its own. When a business has two that overlap (POS purchasing and Procurement, HR employees and Asset management assignees), they cooperate through events and APIs, never by sharing tables. "Standalone first, better together."
- People and organizations live only in the identity service; applications keep their own copies of what they need, updated by events.

## 10. Each business gets its own address per application (18 Nov 2026)
`<application>.<business>.nezal.com`, for example `hr.kasha.nezal.com` and `pos.kasha.nezal.com`.
- Which addresses work is decided by subscriptions: when Kasha pays for POS, `pos.kasha.nezal.com` opens for Kasha's people; an application Kasha does not pay for refuses them.
- Every organization has a unique short name (slug), chosen at sign-up, lower-case letters, digits and hyphens; reserved names (www, api, account, mail, admin…) are refused.
- The address only picks the business (its logo, its sign-in page); permission still comes from the token. An application refuses a token whose organization does not match the address, so a Kasha user cannot open another business's address.
- Sign-in stays at one place, `account.nezal.com`, which sends the person back to the address they came from. One sign-in then works for all of a business's applications.
- HTTPS: one wildcard certificate per business (`*.kasha.nezal.com`), requested when the business is created, by DNS challenge (the DNS provider must be one Caddy supports). It covers every application that business adds later. Locally: `hr.kasha.localhost`.
- Later, a large customer may bring its own address (`hr.kasha.rw`) pointing at ours.

## 11. Nezal sets businesses up; customers ask for access (18 Nov 2026)
There is no self sign-up. A public **Request access** form stores the request and emails Nezal (and thanks the person). A super admin creates the company, its short name and its applications, and the owner receives an invitation to choose a password. Owners will invite their own staff the same way. Super admins can suspend a company (nobody can open its applications) and restore it. Every admin change is in the audit log. The first super admin is created on the server with `python -m app.cli make-admin`.

## 12. Public prices per application (18 Nov 2026)
Super admins set each application's price plans: either one price per business, or prices by number of users in ranges that follow each other (1–5, 6–20, 21+). Plans marked public appear on the public applications page; others are private deals. Amounts are whole numbers in the plan's currency (RWF first), per month or per year.
Prices by number of users are per user and charged like tax brackets: with 1–10 at 10,000 and 11+ at 8,000, 15 users pay 10 × 10,000 + 5 × 8,000.

## 13. Monthly billing, a grace period, and manual payment (18 Nov 2026)
Each company has one payment due date (the end of its trial, then of each paid month) and receives **one invoice covering all its applications** (one per currency if prices differ in currency), priced for its number of people. The invoice is emailed to the owners **5 days before** the due date. If it is unpaid on the due date, an overdue reminder goes out and the applications keep working for a **5-day grace period**; after that the **whole company is locked** (no application opens; data is kept) and told so. A trial becomes paid when its first invoice is paid. **Payments are confirmed by hand** by a super admin (with the mobile money or bank reference): that unlocks the company and moves the due date a month on. A wrong invoice can be cancelled; billing then issues a corrected one. Billing runs every hour (`identity-billing` service) and can be run from the admin area. The 5-day settings and the payment instructions printed on invoices are configurable. Online payment (mobile money, cards) can come later.

## 14. The apps work on phones without internet (3 Dec 2026)
HR (staff self-service), Service Desk, Projects, Tasks and POS are installable web apps that keep working offline; no app store.
- **Opening**: each app's service worker keeps its own page, scripts and styles, so it opens without internet once it has been opened online.
- **Reading**: every answer from the app's own API is kept on the device as it arrives (POS: receipts and stock only; the till keeps its own product list for selling). Offline, the kept answer is shown with the time it was kept. Staff's own things (payslips, leave, clock, my requests, my tasks) are loaded ahead when the app opens.
- **Writing**: changes made offline wait in an outbox on the device and are sent oldest first when the connection is back. Each new thing carries an id chosen on the device, so sending it twice records it once. Clock-ins and stock counts carry the time they were made (at most 3 days old).
- **Clashes**: an edit carries the values the person saw. If someone else changed the same field meanwhile, the server answers 409 `changed_meanwhile` with the current version; the app shows both and the person chooses ("Keep mine" or "Keep theirs"). Fields changed only by someone else are kept (Tasks cards are sent whole, so the server merges field by field).
- **Privacy**: what is kept belongs to the person signed in; signing out (or another person signing in on the device) wipes it. Changes not yet sent are listed and the person is warned before signing out.

