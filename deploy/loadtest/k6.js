// Load test with k6 (https://k6.io): many people using Nezal at once.
//   k6 run -e BASE=https://pos.kasha.nezal.com -e SESSION='<pos_session cookie>' -e CSRF='<pos_csrf cookie>' \
//          -e BRANCH=<branch id> -e PRODUCT=<product id> deploy/loadtest/k6.js
// Take SESSION and CSRF from a signed-in browser (Developer tools > Application > Cookies) of a TEST company:
// the test sells (prices only, "quote") and reads screens; it never pays or changes stock.
import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  scenarios: {
    tills: { executor: 'ramping-vus', startVUs: 1, stages: [
      { duration: '1m', target: 20 }, { duration: '3m', target: 50 }, { duration: '1m', target: 0 } ] },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],          // under 1% errors
    http_req_duration: ['p(95)<800'],         // 95% of answers within 0.8 s
  },
};

const BASE = __ENV.BASE;
const headers = {
  Cookie: `pos_session=${__ENV.SESSION}; pos_csrf=${__ENV.CSRF}`,
  'X-CSRF-Token': __ENV.CSRF,
  'Content-Type': 'application/json',
};

export default function () {
  const me = http.get(`${BASE}/api/me`, { headers });
  check(me, { 'signed in': (r) => r.status === 200 });
  const products = http.get(`${BASE}/api/products?q=a`, { headers });
  check(products, { 'products': (r) => r.status === 200 });
  const quote = http.post(`${BASE}/api/sales/quote`, JSON.stringify({
    branch_id: __ENV.BRANCH, lines: [{ product_id: __ENV.PRODUCT, quantity: 2 }] }), { headers });
  check(quote, { 'price worked out': (r) => r.status === 200 });
  sleep(1 + Math.random() * 2);  // a cashier scanning the next item
}
