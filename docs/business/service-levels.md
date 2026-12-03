# Service levels (draft: the numbers are commitments to decide)

| Commitment | Target |
| --- | --- |
| Availability of each application, per month, outside planned maintenance | [99.5]% |
| Planned maintenance | Announced [48] hours ahead, between [22:00 and 06:00] Kigali time |
| Backups | Every night, restored and checked automatically; kept [14] days; copied off the server |
| Restoring a company's data after a loss | Within [8] hours; at most [24] hours of changes lost |
| Status | Public page: https://account.[domain]/status |

## Support response

| Priority | Example | First answer | Working on it |
| --- | --- | --- | --- |
| Urgent | An application is down; payroll cannot be paid; wrong money posted | [1 hour], every day | Until fixed |
| High | A feature does not work, with no way around it | [4 working hours] | Working days |
| Normal | A question, a feature that works around a problem | [1 working day] | Working days |

Working hours: [Monday to Friday, 08:00–18:00 Kigali time], except public holidays.

## If a target is missed

Availability below the target in a month: a credit of [10]% of that application's monthly fee for each [0.5]% below,
up to [50]%, on request within [30] days.

## How availability is measured

An outside monitor calls `https://account.[domain]/status.json` every minute; it answers 503 when an application does
not answer. Minutes where it answers 503 count as down.
