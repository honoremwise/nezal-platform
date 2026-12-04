# Nezal platform

Shared services for the Nezal products: the identity service (one sign-in for every product), the gateway that gives each product its subdomain, and the RabbitMQ event bus. Products (WMS + POS, HRM, core banking) live in their own repositories and plug into these services.

See [docs/decisions.md](docs/decisions.md) for why things are the way they are.

See [docs/operations.md](docs/operations.md) for backups, error monitoring, staging and tests.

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
| http://pos.&lt;business&gt;.localhost | Nezal POS |
| http://hr.&lt;business&gt;.localhost | Nezal HR |
| http://servicedesk.&lt;business&gt;.localhost | Nezal Service Desk; `/help` is the public help centre |
| http://tasks.&lt;business&gt;.localhost | Nezal Tasks: Kanban boards, projects (portfolio) and OKRs |
| http://projects.&lt;business&gt;.localhost | Nezal Projects: tasks the Asana way, portfolios and goals |
| http://finance.&lt;business&gt;.localhost | Nezal Finance: accounting, invoices and bills, banking, VAT, budgets and reports |

`*.localhost` points at your own machine in modern browsers, so nothing needs to change in `/etc/hosts`.

## Try it

Businesses are set up by Nezal super admins; customers ask for access.

1. Make yourself the first super admin (once):
   ```bash
   docker compose exec identity python -m app.cli make-admin you@example.com "Your Name"
   ```
   It prints a link to choose your password (also in Mailpit). Open it, choose a password, sign in.
2. Open http://account.localhost/admin:
   - **Applications & prices**: switch applications on, add price plans (one price per business, or by number of users). They appear on http://account.localhost/applications.
   - **Companies → Add a company**: name, short name (`kasha`), owner's email, applications. The owner gets an invitation in Mailpit.
3. Open the invitation link (in a private window), choose a password: the owner lands on their applications, e.g. `pos.kasha.localhost`.
4. Anyone can use **Request access** on the sign-in page; it lands in **Access requests**, and **Set up** fills in the company form.

## Identity service

`services/identity` (FastAPI, PostgreSQL, Jinja pages):

| Path | Page |
| --- | --- |
| `/login` | Sign in with email and password |
| `/verify` | Enter the emailed 6-digit code |
| `/applications` | Public list of applications and prices |
| `/request-access` | Ask Nezal for access (stored, emailed to Nezal and to the person) |
| `/invite` | Accept an invitation: choose a password, or join with an existing account |
| `/admin` | Super admins: access requests, companies, applications, prices, audit log |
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

Tests run on PostgreSQL, in a separate `identity_test` database (your real data is never touched): `docker compose run --rm identity-tests`. CI runs the same tests on PostgreSQL and checks that the database migration matches the models.

## Service desk

`services/desk`: requests from a company's staff (IT, finance and travel...) and customers.

- **Desks** for staff or for customers, each with categories, agents (and leads), and response targets per priority.
- **Request types** with the form the company designs: short or long text, number, money, date, date range, a choice
  from a list, tick box, email, phone; each field required or not. New companies start with IT support, Finance and
  travel (mission money, transport, hotel, refund of expenses) and Customer care.
- **Approvals** per request type, in order (for example the HR manager, then the CEO); nobody approves their own request.
- **Deadlines**: the clock stops while a ticket waits for approval or for the requester; the `desk-worker` warns at 75%
  of the time and tells the desk's leads when a ticket is late, and closes resolved tickets after a few days.
- **Customers** use the public help centre (`/help`: articles and a contact form) and the secret link in their emails
  (`/t/<token>`); emails sent to a desk's address are posted to its inbound address by the mail provider.
- **Reports** for leads and administrators; **Get help** in HR and POS opens a request from the page you are on.

Set `DESK_SECRET_KEY` in `.env` (32 random characters or more, different from the other keys). Demo data, after the
account service's `seed-demo`:

```bash
docker compose exec desk-api python -m app.cli seed-demo
```

Tests: `docker compose run --rm desk-tests`.

## Nezal Tasks

Kanban boards in the style of Kanbanize/Businessmap, at `tasks.<business>.<domain>`:

- **Workspaces** hold boards. A **team board** has columns in three stages (to do, in progress, done), sub-columns,
  swimlanes (Standard, Expedite) and **WIP limits** per column, sub-column and lane: over a limit the column turns
  red, or the move is refused when the board is set to block. Cards are dragged from cell to cell.
- **Cards**: type (colour), priority, people, owner, dates, size, tags, checklist, files, comments with @mentions,
  blocked with a reason, history of every move, archive.
- **Initiatives boards** hold projects and goals; team cards link to them ("Part of"), and an initiative's progress
  comes from its cards. The **portfolio** shows every initiative's health, progress, owner and deadline.
- **OKRs & KPIs**: objectives per period, key results with start, target and current value, check-ins that draw the
  trend, and health worked out from progress against time (or set by hand).
- **Analytics** per board: cumulative flow, cycle time (with the 50% and 85% lines), weekly throughput, aging work in
  progress.
- **Deadlines**: a card's due date. Two days before it (and again when it is late) the people on the card (else the
  board's managers) get a bell notice and an email, from the `tasks-worker` service. Cards due soon show amber.
- **Notifications**: the people on a card and its owner hear (bell and email) when it is given to them, moved to
  another column or lane, its title, due date, priority or description changes, it is blocked, archived, commented
  on, or they are @mentioned; never about their own changes.
- **Burndown and burn-up** per board (Analytics, towards a target date) and per initiative (in its card), counting
  cards or sizes, with the forecast finishing day.
- Open boards are for every staff member; private boards only for their members. Board managers change the
  workflow and members; observers only look.

Set `TASKS_SECRET_KEY` in `.env` (32 random characters or more). The business owner adds Nezal Tasks from the account
page. Demo boards, cards and OKRs for Sawa City and Imena Telecom, after the account service's `seed-demo`:

```bash
docker compose exec tasks-api python -m app.cli seed-demo
```

Tests: `docker compose run --rm tasks-tests`.

## Working without internet

**Download Nezal** on the public page installs one app with all the applications, before signing in; it opens
the person's applications after sign-in. Each application can also be installed on its own (the profile menu's
**Get the app**). HR (staff self-service), Service Desk, Projects, Tasks and POS keep working offline: pages opened before open again, and changes
(leave requests, clocking in and out, new requests and replies, tasks and cards, comments, stock counts) wait on
the device and are sent when the connection is back. If someone else changed the same thing meanwhile, the app
shows both versions and the person chooses. The pill in the top bar shows what is waiting. See decision 14
in `docs/decisions.md` and `core/sync.ts` in each app.

## Nezal Projects

Task management in the style of Asana, at `projects.<business>.<domain>` (a separate app from Nezal Tasks):

- **Home**: a greeting, my upcoming, overdue and completed tasks, my projects.
- **My Tasks**: everything given to me in Recently assigned, Today, Upcoming and Later (tasks due today or late
  move to Today on their own), as a list or a board, in my own order; private tasks without a project.
- **Inbox**: what happened on the tasks I follow (assigned, comments, mentions, completions, likes, status
  updates, deadlines); archive what is handled.
- **Projects** of teams, public or private, with owners, editors and commenters, and five views: **Overview**
  (description, roles, key dates, milestones, status updates), **List** (sections, subtasks), **Board**,
  **Timeline** (bars dragged and stretched, dependencies drawn as arrows) and **Calendar** (tasks dragged to
  another day).
- **Tasks**: assignee, start and due dates, priority, milestone, dependencies (no circles), description,
  subtasks, attachments, comments with @mentions, likes, collaborators (followers), and the full activity.
- **Portfolios** of projects with status, progress, owner, dates and the latest update; **Goals** for the company
  or a team, with sub-goals, measured by a number or by their projects' tasks, and progress updates.
- Light by default; dark mode in the profile menu. The `projects-worker` service reminds assignees two days
  before a task is due and when it is late.

Set `PROJECTS_SECRET_KEY` in `.env`. Demo data for Sawa City and Imena Telecom, after the account service's
`seed-demo`:

```bash
docker compose exec projects-api python -m app.cli seed-demo
```

Tests: `docker compose run --rm projects-tests`.

## Nezal Finance

Accounting for small businesses at `finance.<business>.<domain>`, double-entry underneath, plain words on top:

- **Dashboard**: cash in the bank and at hand, profit this financial year, what customers owe and what is owed
  to vendors (and how much is late), income and expenses month by month.
- **Sales**: invoices written from products and services (prices, accounts and VAT filled in), approved into the
  books, sent by email with the PDF, paid in one or more payments, voided (reversed, never deleted); customers
  with what each owes.
- **Purchases**: bills from vendors, paid in parts or at once; expenses paid straight away (cash, MoMo, bank).
- **Banking**: bank, mobile money and cash accounts; the bank's statement uploaded (CSV or Excel), lines
  matched with the books by themselves, the rest matched, added to the books from the statement, or set aside;
  transfers between accounts.
- **Books**: a chart of accounts for a Rwandan small business (VAT 18%, PAYE and RSSB, ...), each account's
  ledger, manual and opening journals, books closed until a date.
- **Reports**: profit and loss (compared with the period before), balance sheet, cash flow, trial balance, aged
  receivables and payables, VAT; printable and downloadable as CSV. **Budgets** per account and month, against
  what was booked. Every change in the history. **Trends** month by month or by quarter (profit, margins, cash and
  how long it lasts, last year, where money comes from, customers and suppliers), also as Excel. **Group reports**
  for companies an owner puts in a group (in the Nezal account), side by side and added up, with what the companies
  sold to and owe each other taken out (eliminations).
- **Stock and orders**: products whose stock is kept here (not those of a Nezal POS till), at average cost; quotes
  made into sales orders or invoices; purchase orders approved, received into stock, then billed; counts and opening
  stock; the Stock account always equals the products' value. Orders in other currencies (goods received at the
  order's rate).
- **Warehouses**: locations (a warehouse, a shop, a van) and their bins; stock per location and bin; goods received
  into, sold from and counted at a location; transfers between them; a planning list of what to buy or make.
- **Manufacturing**: bills of materials (components with scrap, labour and overhead per batch) and production orders:
  planned, released, finished (components out at average cost, the product in at that cost plus labour and overhead,
  in one journal), or taken back.
- **Service**: customers' equipment with its warranty; service contracts invoiced each period (as drafts) and covering
  labour and/or parts; service orders (priority, technician, labour and parts) finished (parts out of stock) and
  invoiced (what the warranty or contract does not cover).
- **Approvals**: rules for bills, purchase orders, bill payments and expenses from an amount up, step by step (a
  role or a named person, each emailed when it is their turn); the one who asks never approves; sent back with a
  reason; the number waiting shown beside Approvals.
- **Fixed assets** depreciated each month (straight line or declining), sold or thrown away with the gain or loss;
  **accruals** that reverse by themselves; **month-end**: a checklist, then the month closed.
- **Currencies**: invoices, bills and payments in USD, EUR and others at the day's rate, exchange gains and losses,
  month-end revaluation.
- **Moving in and connecting**: imports from QuickBooks or any spreadsheet (accounts, customers and vendors, products
  with stock, the opening trial balance, open invoices and bills), previewed first; API keys for other programs
  (described at `/api/docs`); signed **webhooks** telling other systems about changes as they happen (retried, with
  a delivery log); **feeds** that bring bank and MoMo lines by themselves (pushed lines, MTN MoMo
  callbacks, statement emails); the whole books exported as CSV files.

Owners, administrators and people made manager of Finance keep the books; others who may open it read them.
Running Nezal as a business (privacy, contracts, service levels, incidents, support, getting started):
`docs/business/`.

```
docker compose exec finance-api python -m app.cli seed-demo
```

Tests: `docker compose run --rm finance-tests`.

