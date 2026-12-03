# Running Nezal as a business

What a customer needs from Nezal beyond the software: knowing it is up, getting help, knowing what happens to their data,
signing a contract, and getting started. Each document below is a **draft**: the legal ones must be reviewed by a lawyer
admitted in Rwanda before they are published or signed, and every `[bracketed]` blank filled in.

| Document | For | Status |
| --- | --- | --- |
| [Privacy notice](privacy-notice.md) | Everyone whose data Nezal holds | Draft, needs legal review |
| [Data processing agreement](data-processing-agreement.md) | Each customer company (Nezal processes its people's and customers' data) | Draft, needs legal review |
| [Terms of service](terms-of-service.md) | Each customer company | Draft, needs legal review |
| [Service levels](service-levels.md) | Each customer company | Draft: the numbers are commitments to decide |
| [Incidents and data breaches](incidents-and-breaches.md) | Nezal's team | Procedure; check the deadlines with the lawyer |
| [Support](support.md) | Customers and Nezal's team | Ready to use once the contacts are filled in |
| [Getting started guide](onboarding-guide.md) | New customers | Ready to use |

## The law these drafts follow

Rwanda's **Law Nº 058/2021 of 13/10/2021 relating to the protection of personal data and privacy**, supervised by the
**National Cyber Security Authority (NCSA)** through its Data Protection and Privacy Office (dpo.gov.rw). What it means
for Nezal, in short (to confirm with the lawyer):

- **Register.** Nezal processes its customers' people's and customers' data: it registers with the NCSA as a *data
  processor* (and as a *data controller* for its own customers' account data). Customers register as controllers.
- **Keep the data in Rwanda.** Personal data is stored in Rwanda unless Nezal holds an NCSA registration certificate
  authorising storage or transfer outside Rwanda (article 50 of the Law). **Before going live, host the servers and the
  backups in Rwanda**, or obtain that authorisation first. This decides where Nezal is hosted.
- **Breaches: 48 hours.** A processor tells the controller within 48 hours of becoming aware of a personal data breach;
  a controller tells the NCSA within 48 hours (article 43 of the Law). See [incidents and breaches](incidents-and-breaches.md).
- **People's rights.** Access, correction, deletion, objection, portability: the applications let each company export
  and correct its data (Nezal Finance: Settings → Export all data; HR: each employee's record) and Nezal helps on request.
- **Children.** Processing the data of a child under 16 needs a parent's or guardian's consent (Nezal Campus, schools).

## What the platform already does for this

- Each company's data is kept apart by the database itself (row-level security), and every change is in a history.
- Nightly backups, restored and checked automatically (`deploy/backup.sh`, `deploy/restore-test.sh`).
- A public status page (`https://account.<domain>/status`) and `/status.json` for an uptime monitor (it answers 503 when
  something is down, so the monitor alerts).
- Error reports (Sentry or GlitchTip) without personal data.
- Owners export their whole books (Nezal Finance: Settings → Export all data, CSV files in a ZIP).
- Support from inside the applications: "Get help" opens a request in Nezal's own Service Desk.
