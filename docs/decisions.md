# Decisions

Short records of the choices that shape every Nezal product. Newest last.

## 1. Microservices on one platform (18 Nov 2026)
Each product is its own service with its own database and stack: WMS + POS (FastAPI + Angular), HRM (Spring Boot + React), core banking and microfinance (Node.js + Next.js). Products share only login tokens, organization and user ids, APIs and events. No product reads another's tables.

## 2. Single sign-on with Keycloak (18 Nov 2026)
One login for all products through OpenID Connect. Keycloak is free, self-hosted and works with Python, Java and Node.js alike. Realm `nezal`; each product is a client (`pos-web` first).

## 3. Tenants are Keycloak organizations (18 Nov 2026)
A customer business is an organization in the `nezal` realm. Its id travels in the token; every product stores it on every row and enforces separation itself (PostgreSQL row-level security). A user can belong to several organizations.

## 4. One domain, a subdomain per product (18 Nov 2026)
`account.<domain>` for login, `pos.<domain>`, `hr.<domain>`, `bank.<domain>` for products. Caddy routes them; each product serves its web app and `/api` on its own subdomain.

## 5. RabbitMQ for events between products (18 Nov 2026)
Products write events to an outbox in the same transaction as the change, then publish to RabbitMQ. Consumers ignore duplicates by event id.

## 6. Four interface languages from the start (18 Nov 2026)
English, Kinyarwanda, French and Kiswahili in every product and on the login pages. Keycloak has no Kinyarwanda texts of its own, so the login pages need a translation file (to do).

## 7. Order of work (18 Nov 2026)
Single sign-on first, then WMS + POS, then HRM (attendance from fingerprint devices; fingerprint templates stay on the devices), then core banking once licensing is clear.
