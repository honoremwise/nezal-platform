import { APIRequestContext, Page, expect, test } from '@playwright/test';
import { DOMAIN, PASSWORD } from './helpers';

// Demo university Kigali University of Technology (seeded by the account service's and Campus's seed-demo):
// the registrar finds a student, adds one, and checks the curriculum; a lecturer (staff) cannot open student records.
test.describe.configure({ mode: 'serial' });

const UNIVERSITY = 'kigali-university';
const campus = (path = '/') => `http://campus.${UNIVERSITY}.${DOMAIN}${path}`;
const who = (role: string) => `${role}@${UNIVERSITY}.demo.rw`;

async function code(request: APIRequestContext, to: string, after: number): Promise<string> {
  for (let i = 0; i < 30; i++) {
    const res = await request.get(`http://mail.${DOMAIN}/api/v1/search`, { params: { query: `to:"${to}"`, limit: '5' } });
    if (res.ok()) {
      const body = await res.json() as { messages: { Subject: string; Created: string }[] };
      const fresh = body.messages.find((m) => Date.parse(m.Created) >= after - 2000 && /\b\d{6}\b/.test(m.Subject));
      if (fresh) return fresh.Subject.match(/\b(\d{6})\b/)![1];
    }
    await new Promise((r) => setTimeout(r, 1000));
  }
  throw new Error(`no sign-in code for ${to}`);
}

async function signIn(page: Page, email: string): Promise<void> {
  expect(PASSWORD, 'DEMO_PASSWORD must be set').not.toBe('');
  await page.goto(campus('/')).catch(() => undefined);
  await page.waitForURL(/account\./, { timeout: 15_000 });
  const started = Date.now();
  await page.locator('#email').fill(email);
  await page.locator('#password').fill(PASSWORD);
  await page.locator('form[action="/login"] button[type="submit"]').click();
  await page.waitForURL(/\/verify/);
  await page.locator('#code').fill(await code(page.request, email, started));
  await page.locator('form[action="/verify"] button[type="submit"]').click();
  await page.waitForURL((url) => url.hostname.startsWith(`campus.${UNIVERSITY}.`), { timeout: 30_000 });
  await expect(page.locator('h1').first()).toBeVisible();
}

test('the registrar keeps student records', async ({ page }) => {
  await signIn(page, who('registrar'));
  await expect(page).toHaveURL(/\/students/);
  await expect(page.getByText(/^\d+ students$/)).toBeVisible();  // 56 in the demo, more once applicants are enrolled

  await page.goto(campus('/students/new'));
  await page.locator('input[name="first"]').fill('Test');
  await page.locator('input[name="last"]').fill('Student');
  await page.locator('select[name="programme"]').selectOption({ label: 'BIT · Bachelor of Science in Information Technology' });
  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText('Saved.')).toBeVisible();
  await expect(page).toHaveURL(/\/students\/[0-9a-f-]{36}$/);

  await page.goto(campus('/students'));
  await page.locator('main').getByRole('searchbox').fill('Student');
  await page.getByRole('button', { name: 'Find' }).click();
  await expect(page.getByRole('link', { name: 'Test Student' }).first()).toBeVisible();

  await page.goto(campus('/structure'));
  await page.getByRole('link', { name: 'Bachelor of Science in Information Technology' }).click();
  await expect(page.getByText('Data Structures and Algorithms')).toBeVisible();
});

test('a lecturer submits marks; the head checks, the dean approves, the registrar publishes', async ({ page, browser }) => {
  await signIn(page, who('lecturer'));
  await expect(page).toHaveURL(/\/teaching/);
  expect((await page.request.get(campus('/api/students'))).status()).toBe(403);
  await page.locator('tr', { hasText: 'CS102' }).getByRole('link', { name: 'Enter marks' }).click();
  await expect(page.getByRole('heading', { name: /CS102/ })).toBeVisible();
  const inputs = page.locator('input.mark-input');
  const count = await inputs.count();
  expect(count).toBeGreaterThan(0);
  for (let i = 0; i < count; i++) await inputs.nth(i).fill(String(55 + (i % 40)));
  await page.getByRole('button', { name: 'Submit for approval' }).click();
  await expect(page.getByText('Submitted for approval.')).toBeVisible();

  // The head of department checks, the dean approves, the registrar's office publishes.
  for (const [role, button, after] of [['head', 'Check (head of department)', 'Waiting for the dean'], ['dean', 'Approve', 'Approved']] as const) {
    const approver = await browser.newPage();
    await signIn(approver, who(role));
    await approver.goto(campus('/approvals'));
    await approver.locator('.row', { hasText: 'CS102' }).getByRole('link', { name: 'Review' }).click();
    await approver.getByRole('button', { name: button, exact: true }).click();
    await expect(approver.locator('.pill', { hasText: after }).first()).toBeVisible();
    await approver.close();
  }
  const registrar = await browser.newPage();
  await signIn(registrar, who('registrar'));
  await registrar.goto(campus('/marks'));
  await registrar.locator('section.panel', { hasText: 'CS102' }).getByRole('link', { name: 'Open the sheet' }).first().click();
  await registrar.getByRole('button', { name: 'Publish' }).click();
  await expect(registrar.getByText(/Published: the marks count/)).toBeVisible();
  await registrar.goto(campus('/graduation'));
  await expect(registrar.getByRole('heading', { name: 'Final-year students' })).toBeVisible();
  await registrar.goto(campus('/progression'));
  await expect(registrar.getByRole('heading', { name: "The university's rules" })).toBeVisible();
  await registrar.close();

  const visitor = await browser.newPage();
  await visitor.goto(campus('/verify/AAAA-BBBB-CCCC'));
  await expect(visitor.getByText('No transcript has this code at this university.')).toBeVisible();
  await visitor.close();
});

test('an applicant applies, is offered a place, accepts it and is enrolled', async ({ page, browser }) => {
  const visitor = await browser.newPage();
  const email = `applicant.${Date.now()}@example.rw`;
  await visitor.goto(campus('/apply'));
  await expect(visitor.getByRole('heading', { name: /Apply to Kigali University of Technology/ })).toBeVisible();
  await visitor.locator('select[name="first"]').selectOption({ index: 1 });
  await visitor.locator('input[name="first_name"]').fill('Test');
  await visitor.locator('input[name="last_name"]').fill('Applicant');
  await visitor.locator('input[name="dob"]').fill('2006-05-20');
  await visitor.locator('input[name="nationality"]').fill('Rwandan');
  await visitor.locator('input[name="email"]').fill(email);
  await visitor.locator('input[name="phone"]').fill('+250788123456');
  const pdf = { mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4\n% e2e test document\n') };
  const files = visitor.locator('input[type="file"]');
  await files.nth(0).setInputFiles({ name: 'results.pdf', ...pdf });
  await expect(visitor.getByText('✓ results.pdf')).toBeVisible();
  await files.nth(1).setInputFiles({ name: 'id.pdf', ...pdf });
  await expect(visitor.getByText('✓ id.pdf')).toBeVisible();
  await visitor.locator('input[name="truthful"]').check();
  await visitor.getByRole('button', { name: 'Send my application' }).click();
  await visitor.waitForURL(/\/my-application\/[A-Za-z0-9_-]{40,}/);
  await expect(visitor.getByText(/Application APP-\d{4}-\d{5} sent/)).toBeVisible();

  await signIn(page, who('registrar'));
  await page.goto(campus('/admissions'));
  await page.locator('main').getByRole('searchbox').fill(email);
  await page.getByRole('button', { name: 'Find' }).click();
  await page.getByRole('link', { name: 'Test Applicant' }).click();
  await page.locator('select[name="decision"]').selectOption('admit');
  await page.getByRole('button', { name: 'Save the decision' }).click();
  await expect(page.getByText('Saved. The applicant is told by email.')).toBeVisible();

  await visitor.reload();
  await visitor.getByRole('button', { name: 'Accept the place' }).click();
  await expect(visitor.getByText('Offer accepted')).toBeVisible();
  await visitor.getByRole('link', { name: 'Admission letter' }).click();
  await expect(visitor.getByText(/We are pleased to offer you a place at Kigali University of Technology/)).toBeVisible();

  await page.reload();
  await page.getByRole('button', { name: 'Enrol as a student' }).click();
  await expect(page.getByText(/Enrolled with registration number/)).toBeVisible();
  await visitor.close();
});

test('the finance office records a Mobile Money payment, confirms it and prints the receipt', async ({ page }) => {
  await signIn(page, who('finance'));  // named to the finance office by the registrar: starts on payments
  await expect(page).toHaveURL(/\/fees\/payments/);
  await expect(page.getByRole('link', { name: 'Student records' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Applications' })).toHaveCount(0);
  const reg = 'Habimana';
  await page.getByRole('button', { name: 'Record a payment' }).first().click();
  const modal = page.locator('campus-modal');
  await modal.locator('input[name="find"]').fill(reg);
  await modal.getByRole('button', { name: 'Find' }).click();
  await modal.getByRole('button', { name: 'Choose' }).first().click();
  const reference = `MP${Date.now()}`;
  await modal.locator('input[name="amount"]').fill('250000');
  await modal.locator('input[name="reference"]').fill(reference);
  await modal.getByRole('button', { name: 'Record a payment' }).click();
  await expect(page.getByText(/Recorded\. Confirm it/)).toBeVisible();
  const row = page.locator('tr', { hasText: reference });
  await row.getByRole('button', { name: 'Confirm' }).click();
  await expect(page.getByText(/Confirmed: receipt RCT-\d{4}-\d{5}/)).toBeVisible();
  await page.getByRole('button', { name: 'Confirmed' }).click();
  await page.locator('tr', { hasText: reference }).getByRole('link', { name: /RCT-/ }).click();
  await expect(page.getByText(/Receipt RCT-/)).toBeVisible();
  await expect(page.locator('strong', { hasText: '250,000 RWF' })).toBeVisible();  // the amount paid

  await page.goto(campus('/marks'));  // not the finance office's: back to its own start page
  await expect(page).toHaveURL(/\/fees\/payments/);
});

test('a student signs in with their own account and tells finance about a payment', async ({ page }) => {
  await signIn(page, who('student'));
  await expect(page).toHaveURL(/\/student$/);
  await expect(page.getByRole('heading', { name: 'Hello, Belyse' })).toBeVisible();
  expect((await page.request.get(campus('/api/students'))).status()).toBe(403);
  await page.locator('input[name="amount"]').fill('100000');
  await page.locator('input[name="reference"]').fill(`MP${Date.now()}`);
  await page.getByRole('button', { name: 'Send to finance' }).click();
  await expect(page.getByText('Sent. You will get an email once finance confirms it.')).toBeVisible();
  await page.goto(campus('/student/results'));
  await expect(page.getByRole('heading', { name: 'Results' })).toBeVisible();
  await page.goto(campus('/structure'));
  await expect(page).toHaveURL(/\/student$/);
});

test('the registrar reads the reports', async ({ page }) => {
  await signIn(page, who('registrar'));
  await page.goto(campus('/reports'));
  await expect(page.getByRole('cell', { name: 'BIT' }).first()).toBeVisible();
  await page.getByRole('button', { name: 'Payments by month' }).click();
  await expect(page.getByRole('link', { name: 'Download (CSV)' })).toBeVisible();
});

test('a lecturer takes the register and sees their week', async ({ page }) => {
  await signIn(page, who('lecturer'));
  await page.locator('tr', { hasText: 'CS101' }).first().getByRole('link', { name: 'Attendance' }).click();
  await expect(page.getByRole('heading', { name: /CS101/ })).toBeVisible();
  await page.getByRole('button', { name: 'Take the register' }).click();
  await page.locator('input[name="topic"]').fill('Variables and loops');
  const absent = page.getByRole('group').first().getByRole('button', { name: 'Absent' });
  await absent.click();
  await expect(absent).toHaveAttribute('aria-pressed', 'true');
  await page.getByRole('button', { name: 'Save the register' }).click();
  await expect(page.getByText('Variables and loops')).toBeVisible();
  await expect(page.locator('td.num', { hasText: '0.0%' }).first()).toBeVisible();  // the student marked absent

  await page.goto(campus('/teaching/week'));
  await expect(page.getByRole('heading', { name: 'My timetable' })).toBeVisible();
  await expect(page.locator('.week .cls', { hasText: 'CS101' }).first()).toBeVisible();  // the demo timetable
});
