import http from 'k6/http';
import { check } from 'k6';

const BASE = __ENV.SREDA_API_URL || 'http://127.0.0.1:8000';
const P95_MS = Number(__ENV.K6_P95_MS || 500);
const ERROR_RATE = Number(__ENV.K6_ERROR_RATE || 0.01);

export const options = {
  vus: Number(__ENV.K6_VUS || 5),
  duration: __ENV.K6_DURATION || '30s',
  thresholds: {
    http_req_failed: [`rate<${ERROR_RATE}`],
    http_req_duration: [`p(95)<${P95_MS}`],
  },
};

export default function () {
  const health = http.get(`${BASE}/healthz`);
  check(health, {
    'healthz is 200': (r) => r.status === 200,
  });

  const ready = http.get(`${BASE}/readyz`);
  check(ready, {
    'readyz is 200 or 503': (r) => r.status === 200 || r.status === 503,
  });
}
