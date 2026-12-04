# Incidents and data breaches (Nezal's team)

## When something goes down

1. The uptime monitor (calling `/status.json` every minute) alerts [on-call phone / channel].
2. Look: `docker compose ps` (what is unhealthy), `docker compose logs --tail=100 <service>`, the error reports.
3. Post on the status page / tell owners by email if it lasts more than [15] minutes.
4. Fix, then write what happened, why, and what changes so it does not happen again (within [5] working days).

## When personal data may have been exposed (a breach)

A breach: personal data lost, destroyed, changed, disclosed or accessed without authority (a stolen laptop with an
export, a wrong email recipient, an intrusion, a bug showing one company another's data).

**Clock: 48 hours from becoming aware.** Rwanda's Law Nº 058/2021, article 43: a processor tells the controller, and a
controller tells the NCSA, within 48 hours of becoming aware.

| Hour | What |
| --- | --- |
| 0 | Whoever notices tells [the incident lead, phone]. Write down the time. |
| 0–4 | Contain: revoke keys or sessions, block the access, take the affected part offline if needed. Keep the evidence (logs, history). |
| 4–24 | Find out: what data, which companies, how many people, since when, how. |
| < 48 | **Each affected customer company** is told (Nezal is their processor): what happened, what data, how many people, likely consequences, what is done, a contact. |
| < 48 | **The NCSA** is told for the data Nezal controls itself (its customers' account data), through dpo.gov.rw. |
| As soon as possible | The people affected are told when it may harm them (the controller decides; Nezal helps). |
| Within [5] days | Write-up: cause, fix, what changes. Kept in the breach register. |

Keep a **breach register** (date, what, people affected, notifications made and when, actions), even for breaches
that did not need notifying.

Useful tools already in place: every change in each application's history (who, what, when); API keys and bank feed
addresses can be revoked at once; sessions end when an owner removes someone; backups to compare against.
