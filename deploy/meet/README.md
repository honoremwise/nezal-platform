# Nezal video meetings (optional)

Calendar events can always use a **Google Meet, Zoom or Teams link**. Nezal's **own meeting rooms** (video,
audio, screen sharing and chat inside Nezal, only for the event's guests) need a meeting server: Jitsi Meet,
open source, run with Jitsi's official Docker setup. Until it is set up, the "Nezal video meeting" choice is
simply not offered.

## Where to run it

On its own server, not on the Nezal application server: video uses a lot of upload bandwidth.

- A public IP address and a name, e.g. `meet.nezal.com` (with HTTPS)
- Open ports: TCP 443 (and 80 for the certificate), **UDP 10000** (the video itself)
- Start with 4 CPU, 8 GB RAM; bandwidth matters more than CPU

## Install

Follow Jitsi's handbook, "Self-Hosting Guide - Docker" (jitsi.github.io/handbook), using a tagged release of
`docker-jitsi-meet`, not the development branch. In its `.env`, set:

```
PUBLIC_URL=https://meet.nezal.com
ENABLE_AUTH=1
AUTH_TYPE=jwt
JWT_APP_ID=nezal
JWT_APP_SECRET=<a long random value: openssl rand -hex 32>
ENABLE_GUESTS=0
JVB_ADVERTISE_IPS=<the server's public IP>
```

Also run Jitsi's own password generator (`./gen-passwords.sh`) before the first start, as the handbook says.

## Connect Nezal

In Nezal's `.env` (the application server):

```
NEZAL_MEET_URL=https://meet.nezal.com
NEZAL_MEET_SECRET=<the same value as JWT_APP_SECRET above>
```

then `docker compose up -d identity identity-calendar`.

## How sign-in works

Nezal gives each guest a signed token (JWT, HS256) for **one room only**: issuer and audience `nezal`
(`JWT_APP_ID`), subject the meeting server's XMPP domain (`meet.jitsi` by default; if you changed `XMPP_DOMAIN`,
set `IDENTITY_MEET_XMPP_DOMAIN` to the same), the room name, the person's name and email, and moderator rights
for the organiser. The token works from 15 minutes before the start until an hour after the end. Room names are
long and random, and guests are let in only with a token (`ENABLE_GUESTS=0`), so nobody else can join.

## Check it

1. Create an event with "Nezal video meeting" starting in 5 minutes, inviting a colleague.
2. Open it and press **Join**: the room opens inside Nezal, with the camera and microphone check first.
3. The colleague joins from their own account; a person not invited gets "page not found".
4. If the room says the token is not valid: check that `NEZAL_MEET_SECRET` equals `JWT_APP_SECRET`, that the
   server clocks are right, and the XMPP domain.
