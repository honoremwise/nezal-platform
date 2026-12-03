import { Browser, BrowserContext, Page, expect, test } from '@playwright/test';
import { DOMAIN, PASSWORD } from './helpers';

/**
 * The end-to-end test plan (the "Nezal end-to-end test plan" document), automated. Test names start with the
 * plan's step number so results can be written back next to each step. Steps run in order and share what earlier
 * steps made; a failed step does not stop the next ones.
 */
test.describe.configure({ mode: 'default', retries: 0 });
test.setTimeout(90_000);

const SHOP = 'simba-market';
const ORG = 'imena-telecom';
const pos = (path = '/') => `http://pos.${SHOP}.${DOMAIN}${path}`;
const hr = (path = '/') => `http://hr.${ORG}.${DOMAIN}${path}`;
const account = (path = '/') => `http://account.${DOMAIN}${path}`;

interface Who { page: Page; context: BrowserContext; base: string }
const people: Record<string, Who> = {};
const state: Record<string, any> = {};

async function code(page: Page, email: string, after: number): Promise<string> {
  for (let i = 0; i < 30; i++) {
    const res = await page.request.get(`http://mail.${DOMAIN}/api/v1/search`, { params: { query: `to:"${email}"`, limit: '5' } });
    if (res.ok()) {
      const body = await res.json() as { messages: { Subject: string; Created: string }[] };
      const fresh = body.messages.find((m) => Date.parse(m.Created) >= after - 2000 && /\b\d{6}\b/.test(m.Subject));
      if (fresh) return fresh.Subject.match(/\b(\d{6})\b/)![1];
    }
    await new Promise((r) => setTimeout(r, 1000));
  }
  throw new Error(`no sign-in code for ${email}`);
}

/** Signs a person in once (password, then the emailed code) and keeps their browser for the later steps. */
async function as(browser: Browser, key: string, email: string, start: string, base: string): Promise<Who> {
  if (people[key]) return people[key];
  const context = await browser.newContext();
  const page = await context.newPage();
  // The app sends the browser on to the sign-in page at once; that redirect sometimes aborts the first
  // navigation (net::ERR_ABORTED), so wait for the sign-in page itself and try once more if needed.
  for (let attempt = 0; ; attempt++) {
    try {
      await page.goto(start).catch(() => undefined);
      await page.waitForURL(/account\./, { timeout: 15_000 });
      await page.locator('#email').waitFor({ timeout: 15_000 });
      break;
    } catch (err) {
      if (attempt >= 1) throw err;
    }
  }
  const started = Date.now();
  await page.locator('#email').fill(email);
  await page.locator('#password').fill(PASSWORD);
  await page.locator('form[action="/login"] button[type="submit"]').click();
  await page.waitForURL(/\/verify/);
  await page.locator('#code').fill(await code(page, email, started));
  await page.locator('form[action="/verify"] button[type="submit"]').click();
  await page.waitForLoadState('networkidle');
  people[key] = { page, context, base };
  return people[key];
}

async function call(w: Who, method: string, path: string, data?: unknown) {
  const send = async () => {
    const cookies = await w.context.cookies(w.base);
    const csrf = cookies.find((c) => c.name.endsWith('_csrf'))?.value ?? '';
    return w.page.request.fetch(w.base.replace(/\/$/, '') + path, { method, data, headers: { 'X-CSRF-Token': csrf } });
  };
  let res = await send();
  if (res.status() === 401) {
    // The application's 15-minute session ended while the suite ran: opening the app signs in again through
    // Nezal (still signed in there), as it does for a person.
    await w.page.goto(w.base).catch(() => undefined);
    await w.page.waitForLoadState('networkidle').catch(() => undefined);
    res = await send();
  }
  let body: any = null;
  try { body = await res.json(); } catch { /* not JSON */ }
  return { status: res.status(), body, res };
}

const shopOwner = (b: Browser) => as(b, 'shopOwner', `owner@${SHOP}.demo.rw`, pos('/'), pos('/'));
const manager = (b: Browser) => as(b, 'manager', `shop-manager@${SHOP}.demo.rw`, pos('/'), pos('/'));
const cashier = (b: Browser) => as(b, 'cashier', `cashier@${SHOP}.demo.rw`, pos('/'), pos('/'));
const hrManager = (b: Browser) => as(b, 'hrManager', `hr-manager@${ORG}.demo.rw`, hr('/'), hr('/'));
const ceo = (b: Browser) => as(b, 'ceo', `owner@${ORG}.demo.rw`, hr('/'), hr('/'));
const sysadmin = (b: Browser) => as(b, 'sysadmin', `sysadmin@${ORG}.demo.rw`, hr('/'), hr('/'));
const employee = (b: Browser) => as(b, 'employee', `employee@${ORG}.demo.rw`, hr('/'), hr('/'));

/** What the POS steps share, loaded again when a failed step restarted the test process. */
async function shopReady(b: Browser): Promise<void> {
  if (state.p && state.branch) return;
  const o = await shopOwner(b);
  const branches = await call(o, 'GET', '/api/branches');
  state.branch = branches.body.find((x: any) => x.name === 'Simba – City Centre').id;
  state.branch2 = branches.body.find((x: any) => x.name === 'Simba – Kimironko').id;
  const products = await call(o, 'GET', '/api/products?limit=1000');
  state.p = Object.fromEntries(products.body.map((p: any) => [p.sku, p]));
  const list = await call(o, 'GET', '/api/customers');
  state.business = list.body.find((c: any) => c.name === 'Kigali Heights Offices').id;
}

/** Stock in for a step that sells or moves it (the demo's three weeks of sales may have emptied the shelf). */
async function topUp(b: Browser, sku: string, branch: string, quantity = 200): Promise<void> {
  const m = await manager(b);
  const p = state.p[sku];
  const r = await call(m, 'POST', '/api/stock/receive', { id: crypto.randomUUID(), branch_id: branch, note: 'E2E top-up',
    lines: [{ product_id: p.id, quantity, lot_code: p.tracks_lots ? `E2E-${sku}` : null, expires_on: p.tracks_lots ? workday(60) : null }] });
  expect(r.status, JSON.stringify(r.body)).toBe(201);
}

function lastMonth(): string {
  const d = new Date();
  d.setUTCDate(1);
  d.setUTCMonth(d.getUTCMonth() - 1);
  return d.toISOString().slice(0, 7);
}

function workday(daysAhead: number): string {
  const d = new Date(Date.now() + daysAhead * 86_400_000);
  while (d.getUTCDay() === 0 || d.getUTCDay() === 6) d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}

// ---------------------------------------------------------------- 1. System owner

test('1.1-1.3 super admin console, companies, Simba Market', async ({ browser }) => {
  const admin = await as(browser, 'admin', 'superadmin@nezal.demo.rw', account('/login'), account('/'));
  await admin.page.goto(account('/admin'));
  await expect(admin.page.locator('h1').first()).toBeVisible();
  await admin.page.goto(account('/admin/companies'));
  for (const name of ['Simba Market', 'Sawa City', 'Imena Telecom', 'Ikaze Digital Services']) {
    await expect(admin.page.getByText(name).first()).toBeVisible();
  }
  await admin.page.getByText('Simba Market').first().click();
  await expect(admin.page).toHaveURL(/\/admin\/companies\/[0-9a-f-]{36}/);
  state.simbaAdminUrl = admin.page.url();
});

test('1.7-1.8 suspend a company, then restore it', async ({ browser }) => {
  const admin = await as(browser, 'admin', 'superadmin@nezal.demo.rw', account('/login'), account('/'));
  await admin.page.goto(account('/admin/companies'));
  await admin.page.getByText('Ubumwe Shop').first().click();
  await admin.page.getByRole('button', { name: 'Suspend' }).click();
  await expect(admin.page.getByText('Suspended: nobody can open its applications.')).toBeVisible();
  await admin.page.getByRole('button', { name: 'Restore' }).click();
  await expect(admin.page.getByText('Restored.')).toBeVisible();
});

test('1.13-1.17 payroll rates, salary scales and audit pages', async ({ browser }) => {
  const admin = await as(browser, 'admin', 'superadmin@nezal.demo.rw', account('/login'), account('/'));
  for (const path of ['/admin/payroll-rates', '/admin/payroll-rates-us', '/admin/salary-scales', '/admin/audit', '/admin/invoices']) {
    const res = await admin.page.goto(account(path));
    expect(res?.status(), path).toBe(200);
  }
  await admin.page.goto(account('/admin/salary-scales'));
  await expect(admin.page.getByText('Salary scale').first()).toBeVisible();
});

// ---------------------------------------------------------------- 2. Shop owner

test('2.1 POS dashboard', async ({ browser }) => {
  const o = await shopOwner(browser);
  const d = await call(o, 'GET', '/api/dashboard');
  expect(d.status).toBe(200);
  const branches = await call(o, 'GET', '/api/branches');
  expect(branches.body.map((b: any) => b.name)).toEqual(expect.arrayContaining(['Simba – City Centre', 'Simba – Kimironko']));
  state.branch = branches.body.find((b: any) => b.name === 'Simba – City Centre').id;
  state.branch2 = branches.body.find((b: any) => b.name === 'Simba – Kimironko').id;
  const products = await call(o, 'GET', '/api/products?limit=1000');
  expect(products.body.length).toBeGreaterThanOrEqual(69);
});

test('2.3 add a branch, then turn it off', async ({ browser }) => {
  await shopReady(browser);
  const o = await shopOwner(browser);
  const b = await call(o, 'POST', '/api/branches', { name: `Simba – Nyamata ${Date.now() % 10000}`, address: 'Bugesera' });
  expect(b.status).toBe(201);
  const off = await call(o, 'PATCH', `/api/branches/${b.body.id}`, { name: b.body.name, address: 'Bugesera', is_active: false });
  expect(off.body.is_active).toBe(false);
});

test('2.4-2.5 category with VAT, then a product in it', async ({ browser }) => {
  await shopReady(browser);
  const o = await shopOwner(browser);
  const cat = await call(o, 'POST', '/api/categories', { name: `Frozen food ${Date.now() % 10000}`, vat_class: 'B' });
  expect(cat.status).toBe(201);
  const p = await call(o, 'POST', '/api/products', { sku: `FZ-${Date.now() % 100000}`, name: 'Frozen peas 1 kg', category_id: cat.body.id,
    price: 3_500, vat_class: 'B', barcode: `29${Date.now() % 10_000_000_000}` });
  expect(p.status).toBe(201);
  const found = await call(o, 'GET', `/api/products?q=${encodeURIComponent('Frozen peas')}`);
  expect(found.body.length).toBeGreaterThan(0);
});

test('2.6-2.8 packs, future price and shelves of fresh milk', async ({ browser }) => {
  await shopReady(browser);
  const o = await shopOwner(browser);
  const milk = state.p['DA-001'];
  const packs = await call(o, 'GET', `/api/products/${milk.id}/packs`);
  expect(packs.body.some((k: any) => k.name === 'Crate of 24' && k.price === 11_500)).toBeTruthy();
  const future = await call(o, 'POST', `/api/products/${milk.id}/prices`, { price: 550, starts_on: workday(10) });
  expect(future.status).toBe(201);
  const now = await call(o, 'GET', `/api/products/${milk.id}`);
  expect(now.body.price).toBe(500);
  const stock = await call(o, 'GET', `/api/stock?branch_id=${state.branch}&q=DA-001`);
  expect(stock.body[0].shelf).toMatch(/Aisle \d+ · Shelf [A-D]/);
});

test('2.11 coupons are there', async ({ browser }) => {
  await shopReady(browser);
  const o = await shopOwner(browser);
  const c = await call(o, 'GET', '/api/coupons');
  const names = c.body.map((x: any) => x.code ?? x.name);
  expect(names).toEqual(expect.arrayContaining(['KARIBU10', 'WEEKEND5000', 'SCHOOL15']));
});

test('2.12-2.14 supplier, purchase order sent, an order partly received', async ({ browser }) => {
  await shopReady(browser);
  const o = await shopOwner(browser);
  const s = await call(o, 'POST', '/api/suppliers', { name: `Test Supplier ${Date.now() % 10000}`, phone: '0788000111', tin: '109999999' });
  expect(s.status).toBe(201);
  const po = await call(o, 'POST', '/api/purchases', { supplier_id: s.body.id, branch_id: state.branch,
    lines: [{ product_id: state.p['SN-001'].id, quantity: 10, unit_cost: 600 }, { product_id: state.p['SN-002'].id, quantity: 10, unit_cost: 1_100 }] });
  expect(po.status).toBe(201);
  const sent = await call(o, 'POST', `/api/purchases/${po.body.id}/order`);
  expect(sent.body.status).toBe('ordered');
  const before = (await call(o, 'GET', `/api/stock?branch_id=${state.branch}&q=SN-001`)).body[0].quantity;
  const full = await call(o, 'GET', `/api/purchases/${po.body.id}`);
  const got = await call(o, 'POST', `/api/purchases/${po.body.id}/receive`, { id: crypto.randomUUID(),
    lines: [{ line_id: full.body.lines[0].id, quantity: 4 }] });
  expect(got.status).toBe(201);
  expect(got.body.order.status).toBe('partly_received');
  const after = (await call(o, 'GET', `/api/stock?branch_id=${state.branch}&q=SN-001`)).body[0].quantity;
  expect(Number(after) - Number(before)).toBe(4);
});

test('2.15-2.16 business customer balance and a MoMo payment', async ({ browser }) => {
  await shopReady(browser);
  const o = await shopOwner(browser);
  const list = await call(o, 'GET', '/api/customers');
  const kh = list.body.find((c: any) => c.name === 'Kigali Heights Offices');
  expect(kh.credit_limit).toBe(1_500_000);
  state.business = kh.id;
  const fresh = await call(o, 'POST', '/api/customers', { name: `E2E shopper ${Date.now() % 100000}`, phone: '0788555444' });
  state.person = fresh.body.id;  // a new customer: the welcome coupon is still unused
  const one = await call(o, 'GET', `/api/customers/${kh.id}`);
  if (one.body.balance > 1_000) {
    const paid = await call(o, 'POST', `/api/customers/${kh.id}/payments`, { id: crypto.randomUUID(), branch_id: state.branch, method: 'momo',
      amount: 1_000, reference: 'MPTEST1' });
    expect(paid.status).toBe(201);
    expect(paid.body.balance).toBe(one.body.balance - 1_000);
  }
});

test('2.18 reports for the last three weeks', async ({ browser }) => {
  await shopReady(browser);
  const o = await shopOwner(browser);
  for (const path of ['/api/reports/daily', '/api/reports/payments', '/api/reports/products']) {
    expect((await call(o, 'GET', path)).status, path).toBe(200);
  }
  const sales = await call(o, 'GET', '/api/sales?limit=1000');
  const days = new Set(sales.body.map((s: any) => s.created_at.slice(0, 10)));
  expect(days.size).toBeGreaterThanOrEqual(15);
});

// ---------------------------------------------------------------- 3. Cashier and shop manager

async function sell(w: Who, lines: unknown[], payments: unknown[], extra: Record<string, unknown> = {}) {
  return call(w, 'POST', '/api/sales', { id: crypto.randomUUID(), branch_id: state.branch, lines, payments, ...extra });
}

test('3.1 open a shift with a 50,000 float', async ({ browser }) => {
  await shopReady(browser);
  const c = await cashier(browser);
  const s = await call(c, 'POST', '/api/shifts/open', { branch_id: state.branch, opening_float: 50_000 });
  expect([200, 201]).toContain(s.status);
  state.shift = s.body.id;
});

test('3.2 cola and bread, cash with change, 18% VAT', async ({ browser }) => {
  await shopReady(browser);
  const c = await cashier(browser);
  const sale = await sell(c, [{ product_id: state.p['BV-003'].id, quantity: 2 }, { product_id: state.p['BK-001'].id, quantity: 1 }],
    [{ method: 'cash', amount: 5_000 }]);
  expect(sale.status).toBe(201);
  expect(sale.body.total).toBe(2_500);
  expect(sale.body.change).toBe(2_500);
  expect(sale.body.vat).toBeGreaterThan(0);
  state.saleForReturn = sale.body.id;
});

test('3.2b the owner designs the A4 invoice; the sale prints with it', async ({ browser }) => {
  const o = await shopOwner(browser);
  await o.page.goto(pos('/settings/print'));
  await o.page.getByRole('tab', { name: 'A4 invoice' }).click();
  await o.page.getByRole('textbox', { name: /^Title/ }).fill('Tax invoice (test)');
  await o.page.getByRole('textbox', { name: 'Payment details' }).fill('MoMo Pay 123456 (test)');
  await expect(o.page.locator('.preview-pane .d-title')).toHaveText('Tax invoice (test)');
  await o.page.getByRole('button', { name: 'Save' }).click();
  await expect(o.page.getByText('Saved.')).toBeVisible();
  await o.page.goto(pos(`/receipt/${state.saleForReturn}`));
  await expect(o.page.locator('.doc.paper-80mm')).toBeVisible();
  await o.page.getByRole('link', { name: 'Invoice (A4)' }).click();
  await expect(o.page.locator('.doc.paper-a4 .d-title')).toHaveText('Tax invoice (test)');
  await expect(o.page.getByText('MoMo Pay 123456 (test)')).toBeVisible();
  expect((await call(o, 'DELETE', '/api/business/designs/invoice')).status).toBe(200);
});

test('3.3 scale label: tomatoes 1.25 kg, no VAT', async ({ browser }) => {
  await shopReady(browser);
  const c = await cashier(browser);
  const scan = await call(c, 'GET', `/api/scan?code=2000101012504&branch_id=${state.branch}`);
  expect(scan.status).toBe(200);
  expect(scan.body.weighed).toBeTruthy();
  expect(scan.body.label_price).toBe(1_500);
  const q = await call(c, 'POST', '/api/sales/quote', { branch_id: state.branch, lines: [{ product_id: state.p['FP-001'].id, quantity: 1.25 }] });
  expect(q.body.total).toBe(1_500);
  expect(q.body.vat).toBe(0);
});

test('3.4 a crate of milk takes 24 bottles from stock', async ({ browser }) => {
  await shopReady(browser);
  await topUp(browser, 'DA-001', state.branch, 100);
  const c = await cashier(browser);
  const before = Number((await call(c, 'GET', `/api/stock?branch_id=${state.branch}&q=DA-001`)).body[0].quantity);
  const packs = await call(c, 'GET', `/api/products/${state.p['DA-001'].id}/packs`);
  const crate = packs.body.find((k: any) => k.name === 'Crate of 24');
  const sale = await sell(c, [{ product_id: state.p['DA-001'].id, pack_id: crate.id, quantity: 1 }], [{ method: 'momo', amount: 11_500, reference: 'MP1' }]);
  expect(sale.status, JSON.stringify(sale.body)).toBe(201);
  expect(sale.body.total).toBe(11_500);
  const after = Number((await call(c, 'GET', `/api/stock?branch_id=${state.branch}&q=DA-001`)).body[0].quantity);
  expect(before - after).toBe(24);
});

test('3.5 water: buy 2, get 1 free applies by itself', async ({ browser }) => {
  await shopReady(browser);
  const c = await cashier(browser);
  const q = await call(c, 'POST', '/api/sales/quote', { branch_id: state.branch, lines: [{ product_id: state.p['BV-002'].id, quantity: 3 }] });
  expect(q.body.total).toBe(1_200);
  expect(q.body.discounts.length).toBe(1);
});

test('3.6 coupon KARIBU10 gives 10% once per customer', async ({ browser }) => {
  await shopReady(browser);
  const c = await cashier(browser);
  const fresh = await call(await shopOwner(browser), 'POST', '/api/customers', { name: `E2E shopper ${Date.now() % 100000}`, phone: '0788555444' });
  state.person = fresh.body.id;  // a new customer: the welcome coupon is still unused
  const lines = [{ product_id: state.p['RG-001'].id, quantity: 2 }];
  const first = await sell(c, lines, [{ method: 'momo', amount: 13_500, reference: 'MP2' }], { coupon_code: 'KARIBU10', customer_id: state.person, customer_phone: '0788555444' });
  expect(first.status, JSON.stringify(first.body)).toBe(201);
  expect(first.body.discount).toBe(1_500);
  const again = await call(c, 'POST', '/api/sales/quote', { branch_id: state.branch, lines, coupon_code: 'KARIBU10', customer_id: state.person,
    customer_phone: '0788555444' });
  expect(again.status).not.toBe(200);
});

test('3.7-3.8 MoMo, and half cash half card', async ({ browser }) => {
  await shopReady(browser);
  const c = await cashier(browser);
  const momo = await sell(c, [{ product_id: state.p['SN-003'].id, quantity: 2 }], [{ method: 'momo', amount: 2_000, reference: 'MP3' }]);
  expect(momo.status).toBe(201);
  const split = await sell(c, [{ product_id: state.p['HC-004'].id, quantity: 2 }], [{ method: 'cash', amount: 4_500 }, { method: 'card', amount: 4_500, reference: 'POS1' }]);
  expect(split.status).toBe(201);
});

test('3.9-3.10 on account: needs a customer, stops at the credit limit', async ({ browser }) => {
  await shopReady(browser);
  const c = await cashier(browser);
  const ok = await sell(c, [{ product_id: state.p['CO-006'].id, quantity: 2 }], [{ method: 'account', amount: 5_000 }], { customer_id: state.business });
  expect(ok.status, JSON.stringify(ok.body)).toBe(201);
  const none = await sell(c, [{ product_id: state.p['CO-006'].id, quantity: 1 }], [{ method: 'account', amount: 2_500 }]);
  expect(none.body.detail.code).toBe('customer_required');
  const small = await call(await shopOwner(browser), 'POST', '/api/customers', { name: `Small credit ${Date.now() % 10000}`, credit_limit: 1_000 });
  const over = await sell(c, [{ product_id: state.p['CO-006'].id, quantity: 1 }], [{ method: 'account', amount: 2_500 }], { customer_id: small.body.id });
  expect(over.body.detail.code).toBe('over_credit_limit');
});

test('3.11-3.12 a delivery: rider, on the way, delivered', async ({ browser }) => {
  await shopReady(browser);
  await topUp(browser, 'BV-001', state.branch, 100);
  const c = await cashier(browser);
  const sale = await sell(c, [{ product_id: state.p['BV-001'].id, quantity: 6 }], [{ method: 'momo', amount: 3_300, reference: 'MP4' }],
    { delivery_fee: 1_500, delivery_address: 'KG 7 Ave, Kacyiru', customer_name: 'Test buyer', customer_phone: '0788123123' });
  expect(sale.status, JSON.stringify(sale.body)).toBe(201);
  const m = await manager(browser);
  const riders = await call(m, 'GET', '/api/riders');
  const id = sale.body.delivery.id;
  const go = await call(m, 'POST', `/api/deliveries/${id}`, { rider_id: riders.body[0].id, status: 'on_the_way' });
  expect(go.body.status).toBe('on_the_way');
  const done = await call(m, 'POST', `/api/deliveries/${id}`, { status: 'delivered' });
  expect(done.body.status).toBe('delivered');
});

test('3.13 hold a basket, then resume it', async ({ browser }) => {
  await shopReady(browser);
  const c = await cashier(browser);
  const held = await call(c, 'POST', '/api/held', { branch_id: state.branch, label: 'Test: gone to the ATM',
    lines: [{ product_id: state.p['PC-001'].id, quantity: 1 }, { product_id: state.p['PC-002'].id, quantity: 2 }] });
  expect(held.status).toBe(201);
  const back = await call(c, 'POST', `/api/held/${held.body.id}/resume`);
  expect(back.body.basket.lines.length).toBe(2);
});

test('3.14 selling more than the shelf has is refused', async ({ browser }) => {
  await shopReady(browser);
  const c = await cashier(browser);
  const sale = await sell(c, [{ product_id: state.p['FP-005'].id, quantity: 5_000 }], [{ method: 'cash', amount: 1_500_000 }]);
  expect(sale.body.detail.code).toBe('not_enough_stock');
});

test('3.15-3.17 cashier returns wait for the manager: one approved, one rejected', async ({ browser }) => {
  await shopReady(browser);
  const c = await cashier(browser);
  await call(c, 'POST', '/api/shifts/open', { branch_id: state.branch, opening_float: 50_000 });
  await topUp(browser, 'BV-003', state.branch, 50);
  await topUp(browser, 'SN-001', state.branch, 50);
  const bought = await sell(c, [{ product_id: state.p['BV-003'].id, quantity: 2 }, { product_id: state.p['SN-001'].id, quantity: 2 }],
    [{ method: 'cash', amount: 3_000 }]);
  expect(bought.status, JSON.stringify(bought.body)).toBe(201);
  state.saleForReturn = bought.body.id;
  const sold = await call(c, 'GET', `/api/sales/${state.saleForReturn}/returnable`);
  expect(sold.status).toBe(200);
  const line = sold.body[0];
  const cn = await call(c, 'POST', '/api/returns', { id: crypto.randomUUID(), sale_id: state.saleForReturn, reason: 'Damaged packaging',
    restock: true, refund_method: 'cash', lines: [{ sale_line_id: line.sale_line_id, quantity: 1 }] });
  expect(cn.status, JSON.stringify(cn.body)).toBe(201);
  expect(cn.body.status).toBe('pending');
  const m = await manager(browser);
  // The cash comes out of the cashier's open till: the manager approves without opening one.
  const ok = await call(m, 'POST', `/api/returns/${cn.body.id}/approve`, { note: 'Checked' });
  expect(ok.status, JSON.stringify(ok.body)).toBe(200);
  expect(ok.body.status).toBe('approved');
  const second = await call(c, 'POST', '/api/returns', { id: crypto.randomUUID(), sale_id: state.saleForReturn, reason: 'Changed mind',
    restock: true, refund_method: 'cash', lines: [{ sale_line_id: sold.body[1].sale_line_id, quantity: 1 }] });
  const no = await call(m, 'POST', `/api/returns/${second.body.id}/reject`, { note: 'Sold too long ago' });
  expect(no.body.status).toBe('rejected');
});

test('3.19 close the shift 1,000 short', async ({ browser }) => {
  await shopReady(browser);
  const c = await cashier(browser);
  const now = await call(c, 'GET', `/api/shifts/current?branch_id=${state.branch}`);
  const closed = await call(c, 'POST', `/api/shifts/${now.body.id}/close`, { counted_cash: now.body.expected_cash - 1_000, note: 'Test count' });
  expect(closed.status).toBe(200);
  expect(closed.body.difference).toBe(-1_000);
});

test('3.20 cashier cannot reach owner pages', async ({ browser }) => {
  await shopReady(browser);
  const c = await cashier(browser);
  for (const path of ['/api/reports/daily', '/api/dashboard', '/api/purchases']) {
    expect((await call(c, 'GET', path)).status, path).toBe(403);
  }
  expect((await call(c, 'POST', '/api/coupons', { name: 'x', kind: 'percent', percent: 50 })).status).toBe(403);
  expect((await call(c, 'POST', '/api/stock/adjust', { id: crypto.randomUUID(), branch_id: state.branch, product_id: state.p['SN-001'].id,
    quantity: 5, reason: 'found' })).status).toBe(403);
  await c.page.goto(pos('/purchases'));
  await expect(c.page).not.toHaveURL(/\/purchases$/);
});

// ---------------------------------------------------------------- 4. Expiring items and stock

test('4.1-4.3 batches and expiry alerts', async ({ browser }) => {
  await shopReady(browser);
  const m = await manager(browser);
  const milk = await call(m, 'GET', `/api/stock?branch_id=${state.branch}&q=DA-003`);
  expect(milk.body[0].batches.length).toBeGreaterThan(0);
  const alerts = await call(m, 'GET', `/api/stock/alerts?branch_id=${state.branch}&days=60`);
  expect(alerts.body.expiring.length).toBeGreaterThan(0);
  state.expired = alerts.body.expiring.find((e: any) => e.expired);
  const week = await call(m, 'GET', `/api/stock/alerts?branch_id=${state.branch}&days=7`);
  expect(week.body.expiring.every((e: any) => e.days_left <= 7)).toBeTruthy();
});

test('4.4 the till takes the batch that expires first', async ({ browser }) => {
  await shopReady(browser);
  const m = await manager(browser);
  const before = await call(m, 'GET', `/api/stock?branch_id=${state.branch2}&q=DA-004`);
  const first = before.body[0].batches[0];
  await call(m, 'POST', '/api/shifts/open', { branch_id: state.branch2, opening_float: 0 });
  const sale = await call(m, 'POST', '/api/sales', { id: crypto.randomUUID(), branch_id: state.branch2,
    lines: [{ product_id: state.p['DA-004'].id, quantity: 1 }], payments: [{ method: 'momo', amount: 700, reference: 'MP5' }] });
  expect(sale.status, JSON.stringify(sale.body)).toBe(201);
  const after = await call(m, 'GET', `/api/stock?branch_id=${state.branch2}&q=DA-004`);
  const same = after.body[0].batches.find((b: any) => b.id === first.id);
  expect(Number(first.quantity) - Number(same?.quantity ?? 0)).toBe(1);
});

test('4.5 remove an expired batch', async ({ browser }) => {
  await shopReady(browser);
  test.skip(!state.expired, 'no expired batch in this branch');
  const m = await manager(browser);
  const stock = await call(m, 'GET', `/api/stock?branch_id=${state.branch}&q=${state.expired.sku}`);
  const batch = stock.body[0].batches.find((b: any) => b.code === state.expired.batch);
  const adj = await call(m, 'POST', '/api/stock/adjust', { id: crypto.randomUUID(), branch_id: state.branch, product_id: state.expired.product_id,
    lot_id: batch.id, quantity: -Number(batch.quantity), reason: 'expired', note: 'Test: expired' });
  expect(adj.status, JSON.stringify(adj.body)).toBe(201);
  const alerts = await call(m, 'GET', `/api/stock/alerts?branch_id=${state.branch}&days=60`);
  expect(alerts.body.expiring.some((e: any) => e.batch === state.expired.batch && e.product_id === state.expired.product_id)).toBeFalsy();
});

test('4.6-4.9 damaged, found, transfer and count', async ({ browser }) => {
  await shopReady(browser);
  const m = await manager(browser);
  const q = async (b: string, sku: string) => Number((await call(m, 'GET', `/api/stock?branch_id=${b}&q=${sku}`)).body[0].quantity);
  const p0 = await q(state.branch, 'FP-006');
  expect((await call(m, 'POST', '/api/stock/adjust', { id: crypto.randomUUID(), branch_id: state.branch, product_id: state.p['FP-006'].id, quantity: -2, reason: 'damaged' })).status).toBe(201);
  expect((await call(m, 'POST', '/api/stock/adjust', { id: crypto.randomUUID(), branch_id: state.branch, product_id: state.p['FP-006'].id, quantity: 1, reason: 'found' })).status).toBe(201);
  expect(await q(state.branch, 'FP-006')).toBe(p0 - 1);
  await topUp(browser, 'BV-001', state.branch, 50);
  const a0 = await q(state.branch, 'BV-001');
  const b0 = await q(state.branch2, 'BV-001');
  const t = await call(m, 'POST', '/api/stock/transfer', { id: crypto.randomUUID(), from_branch_id: state.branch, to_branch_id: state.branch2,
    lines: [{ product_id: state.p['BV-001'].id, quantity: 20 }] });
  expect(t.status, JSON.stringify(t.body)).toBe(201);
  expect(await q(state.branch, 'BV-001')).toBe(a0 - 20);
  expect(await q(state.branch2, 'BV-001')).toBe(b0 + 20);
  const s0 = await q(state.branch, 'HC-001');
  const count = await call(m, 'POST', '/api/stock/count', { id: crypto.randomUUID(), branch_id: state.branch, product_id: state.p['HC-001'].id, counted: s0 - 2 });
  expect(count.status).toBe(201);
  expect(await q(state.branch, 'HC-001')).toBe(s0 - 2);
});

test('4.10-4.11 receiving dated goods needs a batch code', async ({ browser }) => {
  await shopReady(browser);
  const m = await manager(browser);
  const ok = await call(m, 'POST', '/api/stock/receive', { id: crypto.randomUUID(), branch_id: state.branch,
    lines: [{ product_id: state.p['DA-005'].id, quantity: 10, lot_code: `TEST-${Date.now() % 100000}`, expires_on: workday(5) }] });
  expect(ok.status).toBe(201);
  const no = await call(m, 'POST', '/api/stock/receive', { id: crypto.randomUUID(), branch_id: state.branch,
    lines: [{ product_id: state.p['DA-005'].id, quantity: 10 }] });
  expect(no.body.detail.code).toBe('lot_required');
});

test('4.12 stock history', async ({ browser }) => {
  await shopReady(browser);
  const m = await manager(browser);
  const h = await call(m, 'GET', `/api/stock/history?branch_id=${state.branch}`);
  expect(h.status).toBe(200);
});

// ---------------------------------------------------------------- 5. HR manager

test('5.1-5.4 overview, org chart, departments', async ({ browser }) => {
  const h = await hrManager(browser);
  const dash = await call(h, 'GET', '/api/dashboard');
  expect(dash.body.headcount).toBeGreaterThanOrEqual(75);
  const depts = await call(h, 'GET', '/api/departments');
  const tec = depts.body.find((d: any) => d.code === 'TEC');
  const ran = depts.body.find((d: any) => d.code === 'RAN');
  expect(ran.parent_id).toBe(tec.id);
  const detail = await call(h, 'GET', `/api/departments/${ran.id}`);
  expect(detail.body.head).toBeTruthy();
  expect(detail.body.cost_centre).toBe('310');
  state.tec = tec.id;
  state.ran = ran.id;
  await h.page.goto(hr('/org-chart'));
  await expect(h.page.getByText('Chief Executive Officer').first()).toBeVisible();
});

test('5.6 a department cannot go under its own department', async ({ browser }) => {
  const h = await hrManager(browser);
  const r = await call(h, 'PATCH', `/api/departments/${state.tec}`, { name: 'Technology', parent_id: state.ran });
  expect(r.body.detail.code).toBe('parent_loop');
});

test('5.9 a bank account change waits for a second person', async ({ browser }) => {
  const h = await hrManager(browser);
  const list = await call(h, 'GET', '/api/employees?q=Field%20Maintenance');
  const target = list.body[0];
  const e = (await call(h, 'GET', `/api/employees/${target.id}`)).body;
  const keys = ['first_name', 'last_name', 'gender', 'date_of_birth', 'national_id', 'rssb_number', 'tin', 'phone', 'email', 'address',
    'department_id', 'job_title', 'manager_id', 'hire_date', 'emergency_name', 'emergency_phone', 'bank_name', 'bank_account',
    'momo_number', 'note', 'pay_group_id', 'overtime_eligible'];
  const body: any = Object.fromEntries(keys.filter((k) => k in e).map((k) => [k, e[k]]));
  body.bank_name = 'Bank of Kigali';
  body.bank_account = '400099998888';
  const r = await call(h, 'PATCH', `/api/employees/${e.id}`, body);
  expect(r.status, JSON.stringify(r.body)).toBe(200);
  expect(r.body.pending_payment).toBeTruthy();
  const self = await call(h, 'POST', `/api/employees/${e.id}/payment-details/confirm`);
  expect(self.body.detail.code).toBe('confirm_other_person');
  state.bankChange = e.id;
});

test('5.12-5.13 leave: employee asks, bell for HR, HR approves, employee told', async ({ browser }) => {
  const emp = await employee(browser);
  const types = await call(emp, 'GET', '/api/leave/types');
  const annual = types.body.find((t: any) => t.is_annual);
  const day = workday(30);
  const asked = await call(emp, 'POST', '/api/leave/requests', { leave_type_id: annual.id, start_date: day, end_date: day });
  expect(asked.status, JSON.stringify(asked.body)).toBe(201);
  const self = await call(emp, 'POST', `/api/leave/requests/${asked.body.id}/approve`, {});
  expect(self.status).toBeGreaterThanOrEqual(400);
  const h = await hrManager(browser);
  const bell = await call(h, 'GET', '/api/notifications');
  expect(bell.body.items.some((n: any) => n.link === '/leave')).toBeTruthy();
  const ok = await call(h, 'POST', `/api/leave/requests/${asked.body.id}/approve`, {});
  expect(ok.body.status).toBe('approved');
  const mine = await call(emp, 'GET', '/api/notifications');
  expect(mine.body.items.some((n: any) => /approved/i.test(n.title))).toBeTruthy();
});

test('5.17 training for a department with a quiz', async ({ browser }) => {
  const h = await hrManager(browser);
  const depts = await call(h, 'GET', '/api/departments');
  const cx = depts.body.find((d: any) => d.code === 'CXP');
  const course = await call(h, 'POST', '/api/courses', { name: `Customer care basics ${Date.now() % 1000}`, mandatory: true,
    audience: 'selected', department_ids: [cx.id], due_date: workday(14), pass_mark: 60 });
  expect(course.status, JSON.stringify(course.body)).toBe(201);
  state.course = course.body.id;
});

test('5.23 an announcement reaches everyone', async ({ browser }) => {
  const h = await hrManager(browser);
  const a = await call(h, 'POST', '/api/announcements', { title: 'E2E: office closed Friday', body: 'Public holiday.', email: false });
  expect(a.status).toBe(201);
  const emp = await employee(browser);
  const bell = await call(emp, 'GET', '/api/notifications');
  expect(bell.body.items.some((n: any) => n.title === 'Announcement: E2E: office closed Friday')).toBeTruthy();
});

test('5.25 HR manager asks a raise and cannot approve it', async ({ browser }) => {
  const h = await hrManager(browser);
  const list = await call(h, 'GET', '/api/employees?q=Payroll%20Officer');
  const who = list.body[0];
  const ch = await call(h, 'POST', '/api/pay-changes', { employee_id: who.id, reason: 'merit', effective_date: workday(20), new_salary: 1_550_000 });
  expect(ch.status, JSON.stringify(ch.body)).toBe(201);
  expect(ch.body.status).toBe('pending');
  const self = await call(h, 'POST', `/api/pay-changes/${ch.body.id}/approve`, {});
  expect(self.body.detail.code).toBe('approve_other_person');
  state.payChange = ch.body.id;
});

test('5.26-5.30 payroll made by one person, approved by the HR manager (one step only)', async ({ browser }) => {
  const s = await sysadmin(browser);
  let run = await call(s, 'POST', '/api/payroll/runs', { month: lastMonth() });
  if (run.status !== 201) {
    const runs = await call(s, 'GET', '/api/payroll/runs');
    run = await call(s, 'GET', `/api/payroll/runs/${runs.body.find((r: any) => r.month === lastMonth()).id}`);
  }
  expect(run.body.employees).toBeGreaterThanOrEqual(75);
  state.run = run.body.id;
  const own = await call(s, 'POST', `/api/payroll/runs/${state.run}/approve`);
  expect(own.body.detail.code).toBe('approve_other_person');
  const h = await hrManager(browser);
  const step = await call(h, 'POST', `/api/payroll/runs/${state.run}/approve`);
  expect(step.status, JSON.stringify(step.body)).toBe(200);
  expect(step.body.waiting_for).toBe('owner');
  const twice = await call(h, 'POST', `/api/payroll/runs/${state.run}/approve`);
  expect(twice.body.detail.code).toBe('approved_one_step');
});

// ---------------------------------------------------------------- 6. CEO

test('6.1-6.4 CEO: bell, send back, then final approval', async ({ browser }) => {
  const c = await ceo(browser);
  const bell = await call(c, 'GET', '/api/notifications');
  expect(bell.body.items.some((n: any) => n.title.startsWith('Payroll to approve'))).toBeTruthy();
  const back = await call(c, 'POST', `/api/payroll/runs/${state.run}/reject`, { note: 'E2E: please check overtime' });
  expect(back.body.approvals).toEqual([]);
  const h = await hrManager(browser);
  expect((await call(h, 'POST', `/api/payroll/runs/${state.run}/approve`)).body.waiting_for).toBe('owner');
  const done = await call(c, 'POST', `/api/payroll/runs/${state.run}/approve`);
  expect(done.body.status).toBe('approved');
});

test('6.5-6.7 payment files, journal, payslip emails, paid', async ({ browser }) => {
  const c = await ceo(browser);
  for (const path of ['payment-file.csv', 'payment-file.csv?channel=bank', 'payment-file.csv?channel=momo', 'journal.csv', 'declaration.csv']) {
    const r = await call(c, 'GET', `/api/payroll/runs/${state.run}/${path}`);
    expect(r.status, path).toBe(200);
  }
  const mail = await call(c, 'POST', `/api/payroll/runs/${state.run}/email-payslips`);
  expect(mail.body.sent).toBeGreaterThan(0);
  const paid = await call(c, 'POST', `/api/payroll/runs/${state.run}/paid`);
  expect(paid.body.status).toBe('paid');
});

test('6.9 CEO confirms the new bank account', async ({ browser }) => {
  const c = await ceo(browser);
  const r = await call(c, 'POST', `/api/employees/${state.bankChange}/payment-details/confirm`);
  expect(r.status, JSON.stringify(r.body)).toBe(200);
  expect(r.body.pending_payment).toBeNull();
});

test('6.10 CEO approves the raise', async ({ browser }) => {
  const c = await ceo(browser);
  const r = await call(c, 'POST', `/api/pay-changes/${state.payChange}/approve`, {});
  expect(r.status, JSON.stringify(r.body)).toBe(200);
  expect(r.body.status).toBe('approved');
});

test('6.12-6.14 sign-ins page and signing an employee out everywhere', async ({ browser }) => {
  const emp = await employee(browser);
  expect((await call(emp, 'GET', '/api/me')).status).toBe(200);
  const c = await ceo(browser);
  const rows = await call(c, 'GET', '/api/sessions');
  const mine = rows.body.find((r: any) => r.current);
  expect(mine).toBeTruthy();
  const theirs = rows.body.find((r: any) => r.email === `employee@${ORG}.demo.rw` && !r.ended_at);
  expect(theirs.online).toBeTruthy();
  expect((await call(c, 'POST', `/api/sessions/users/${mine.user_id}/end`)).body.detail.code).toBe('not_yourself');
  const out = await call(c, 'POST', `/api/sessions/users/${theirs.user_id}/end`);
  expect(out.body.ended).toBeGreaterThan(0);
  const after = await call(emp, 'GET', '/api/me');
  expect(after.status).toBe(401);
  expect(after.body.detail.code).toBe('session_ended');
  delete people['employee'];  // they sign in again (password and code) for section 7
});

test('6.15 personal data retention setting', async ({ browser }) => {
  const c = await ceo(browser);
  const r = await call(c, 'PUT', '/api/settings/privacy', { retention_years: 10 });
  expect(r.body.retention_years).toBe(10);
});

test('6.18 change history', async ({ browser }) => {
  const c = await ceo(browser);
  const r = await call(c, 'GET', '/api/change-log');
  expect(r.body.length).toBeGreaterThan(0);
});

// ---------------------------------------------------------------- 7. Employee

test('7.1-7.3 employee sees only their own pages', async ({ browser }) => {
  const emp = await employee(browser);
  expect((await call(emp, 'GET', '/api/employees')).status).toBe(403);
  expect((await call(emp, 'GET', '/api/payroll/runs')).status).toBe(403);
  await emp.page.goto(hr('/my-pay'));
  await expect(emp.page.locator('h1').first()).toBeVisible();
});

test('7.2 profile photo', async ({ browser }) => {
  const emp = await employee(browser);
  // A 1x1 PNG.
  const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64');
  const cookies = await emp.context.cookies(hr('/'));
  const csrf = cookies.find((c) => c.name.endsWith('_csrf'))?.value ?? '';
  const r = await emp.page.request.fetch(hr('/api/me/photo'), { method: 'PUT', data: png, headers: { 'Content-Type': 'image/png', 'X-CSRF-Token': csrf } });
  expect(r.status()).toBe(200);
  const me = await call(emp, 'GET', '/api/me');
  expect(me.body.photo).toBeTruthy();
});

test('7.7 payslips: only approved ones, PDF downloads', async ({ browser }) => {
  const emp = await employee(browser);
  const slips = await call(emp, 'GET', '/api/me/payslips');
  expect(slips.body.length).toBeGreaterThan(0);
  const pdf = await call(emp, 'GET', `/api/payslips/${slips.body[0].id}/payslip.pdf`);
  expect(pdf.status).toBe(200);
});

test('7.15 download my data', async ({ browser }) => {
  const emp = await employee(browser);
  const r = await call(emp, 'GET', '/api/me/personal-data.json');
  expect(r.body.person.email).toBe(`employee@${ORG}.demo.rw`);
  expect(r.body.who_looked).toBeDefined();
});

test('7.16-7.17 directory hides pay; other payslips not found', async ({ browser }) => {
  const emp = await employee(browser);
  const dir = await call(emp, 'GET', '/api/directory');
  expect(dir.body.length).toBeGreaterThan(50);
  expect(JSON.stringify(dir.body)).not.toMatch(/bank_account|gross_salary|national_id/);
  const c = await ceo(browser);
  const run = await call(c, 'GET', `/api/payroll/runs/${state.run}`);
  const other = run.body.slips.find((s: any) => s.employee !== 'Aline Ingabire');
  expect((await call(emp, 'GET', `/api/payslips/${other.id}`)).status).toBe(404);
});

// ---------------------------------------------------------------- 8. Across everyone

test('8.3 nobody approves their own leave', async ({ browser }) => {
  const h = await hrManager(browser);
  const types = await call(h, 'GET', '/api/leave/types');
  const annual = types.body.find((t: any) => t.is_annual);
  const day = workday(40);
  const asked = await call(h, 'POST', '/api/leave/requests', { leave_type_id: annual.id, start_date: day, end_date: day });
  expect(asked.status, JSON.stringify(asked.body)).toBe(201);
  expect((await call(h, 'POST', `/api/leave/requests/${asked.body.id}/approve`, {})).status).toBeGreaterThanOrEqual(400);
});

test('8.4 online status for people signed in', async ({ browser }) => {
  const h = await hrManager(browser);
  const p = await call(h, 'GET', '/api/presence');
  expect(p.body.online.length).toBeGreaterThan(0);
});

test('8.7 an Imena account cannot open Simba Market HR', async ({ browser }) => {
  const h = await hrManager(browser);
  await h.page.goto(`http://hr.${SHOP}.${DOMAIN}/`);
  await h.page.waitForLoadState('networkidle');
  expect(h.page.url()).not.toMatch(new RegExp(`^http://hr\\.${SHOP}\\.[^/]+/(employees|payroll)`));
  await expect(h.page.getByText(/not a member|no access|not part|does not use|cannot open/i).first()).toBeVisible();
});

test('calendar: an event with a Meet link, then seen from the calendar button in HR', async ({ browser }) => {
  const emp = await employee(browser);
  const tomorrow = new Date(Date.now() + 24 * 3600 * 1000).toISOString().slice(0, 10);
  await emp.page.goto(account('/calendar/new'));
  await emp.page.locator('#title').fill('Team check-in (test)');
  await emp.page.locator('#day').fill(tomorrow);
  await emp.page.locator('#start').fill('10:00');
  await emp.page.locator('#end').fill('10:30');
  await emp.page.locator('input[name="meeting"][value="link"]').check();
  await emp.page.locator('#meeting_url').fill('https://meet.google.com/abc-defg-hij');
  await emp.page.getByRole('button', { name: 'Create and invite' }).click();
  await expect(emp.page.getByRole('link', { name: /Join · Google Meet/ })).toBeVisible();
  await emp.page.goto(hr('/'));
  await emp.page.getByRole('button', { name: /^Calendar/ }).click();
  await expect(emp.page.locator('.cal-panel').getByText('Team check-in (test)')).toBeVisible();
});

// Phone screens: nothing may make the page scroll sideways (a common phone bug), on the screens people use on a
// phone most: the till, HR's own pages, the calendar, and the clock-in page opened from the gate.
async function sideways(w: Who, url: string): Promise<string[]> {
  await w.page.setViewportSize({ width: 390, height: 844 });
  await w.page.goto(url);
  await w.page.waitForLoadState('networkidle');
  const out = await w.page.evaluate(() => {
    const width = window.innerWidth;
    if (document.documentElement.scrollWidth <= width + 1) return [];
    const wide: string[] = [];
    document.querySelectorAll('body *').forEach((el) => {
      const r = el.getBoundingClientRect();
      const style = getComputedStyle(el);
      if (r.right > width + 1 && r.width > 0 && style.position !== 'fixed' && !el.closest('.table-wrap, .cal-scroll, [data-scrolls]')) {
        wide.push(`${el.tagName.toLowerCase()}.${String((el as HTMLElement).className).trim().replace(/\s+/g, '.')} (${Math.round(r.right)}px)`);
      }
    });
    return wide.slice(0, 5);
  });
  await w.page.setViewportSize({ width: 1280, height: 720 });
  return out.map((x) => `${url}: ${x}`);
}

test('phone screens do not scroll sideways', async ({ browser }) => {
  const c = await cashier(browser);
  const emp = await employee(browser);
  const found: string[] = [];
  for (const url of [pos('/'), pos('/sell')]) found.push(...await sideways(c, url));
  for (const url of [hr('/'), hr('/leave'), hr('/my-pay'), hr('/clock?c=x'), account('/calendar'), account('/calendar/new'), account('/home?stay=1')]) {
    found.push(...await sideways(emp, url));
  }
  expect(found, found.join('\n')).toEqual([]);
});

test('each application can be installed on a phone (manifest, icons, background script)', async ({ browser }) => {
  const c = await cashier(browser);
  for (const base of [pos(''), hr(''), `http://servicedesk.${ORG}.${DOMAIN}`, account('')]) {
    const m = await c.page.request.get(`${base}/manifest.webmanifest`);
    expect(m.status(), base).toBe(200);
    const manifest = await m.json();
    expect(manifest.display, base).toBe('standalone');
    const icon = manifest.icons.find((i: any) => i.sizes === '512x512');
    expect((await c.page.request.get(new URL(icon.src, base + '/').toString())).status(), base).toBe(200);
    if (base !== account('')) expect((await c.page.request.get(`${base}/sw.js`)).status(), base).toBe(200);
  }
});

test('the public page at the main domain leads to sign-in and access requests', async ({ page }) => {
  await page.goto(`http://${DOMAIN}/`);
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Pay your people');
  await expect(page.getByRole('link', { name: 'Sign in' }).first()).toHaveAttribute('href', /account\..*\/login/);
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
});

test('pay trends: charts of approved payrolls', async ({ browser }) => {
  const h = await hrManager(browser);
  const api = await call(h, 'GET', '/api/reports/pay-trends?months=12');
  expect(api.status, JSON.stringify(api.body)).toBe(200);
  expect(api.body.months.length).toBeGreaterThanOrEqual(1);
  const m = api.body.months[api.body.months.length - 1];
  const parts = Object.values(m.parts as Record<string, number>).reduce((a, b) => a + b, 0);
  expect(parts).toBe(m.employer_cost);  // where the money goes adds up to the cost
  await h.page.setViewportSize({ width: 1440, height: 1000 });
  await h.page.goto(hr('/payroll/trends'));
  await expect(h.page.locator('svg.chart').first()).toBeVisible();
  expect(await h.page.locator('svg.chart').count()).toBeGreaterThanOrEqual(4);
  await h.page.screenshot({ path: 'test-results/pay-trends.png', fullPage: true });
  if (process.env.PRINT_TRENDS) {  // the rendered page in the log, to look at it outside CI
    const html = Buffer.from(await h.page.content()).toString('base64');
    for (let i = 0; i < html.length; i += 8000) console.log(`TRENDS-HTML ${i / 8000} ${html.slice(i, i + 8000)}`);
  }
});
