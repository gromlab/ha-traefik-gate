# ha-traefik-gate

**Status: first beta (v1.0.0-beta).**

Home Assistant custom integration that acts as a drawbridge for your Traefik reverse proxy: flip a switch to let external traffic through to something for a while, and it locks itself back down when the timer runs out.

## What it does

Define as many timer-based access gates as you need — each one an HA switch Traefik checks via ForwardAuth before letting external traffic through. When a gate's switch is toggled on, Traefik allows external traffic through for the configured duration. When the timer expires (or the switch is turned off), traffic is blocked. LAN and Tailscale CGNAT addresses bypass the gate automatically, entirely at the Traefik routing layer.

A standalone aiohttp HTTP server listens on a configurable port (default `8082`) and responds to Traefik ForwardAuth calls at `/auth/<gate_id>` — one URL per gate.

### Response behavior

| Situation | Status | Body |
|---|---|---|
| Gate open (switch on, session active) | `200` | `ok` |
| Gate closed (switch off, or session expired) | `404` | `404 page not found` |
| `gate_id` not recognized | `404` | `404 page not found` |

Denied requests deliberately mimic Traefik's own native response for a hostname with no router at all (same status, body, and `Content-Type`/`X-Content-Type-Options` headers) rather than returning an explicit `403`/"blocked". Since Traefik passes a ForwardAuth failure response through to the client verbatim, this means an external prober can't distinguish "this service is gated off right now" from "no such service exists" — closing off a way to enumerate real services from outside. (Since v1.0.1-beta; earlier versions returned `403`/"blocked" and `404`/"unknown gate".)

## Entities

Every gate gets the same standard bundle, grouped under one HA device named after the gate:

| Entity | Type | Description |
|---|---|---|
| Access | Switch | Toggle the gate's external access |
| Default Duration | Number | Session length when the switch is turned on (1-hour increments, 1-hour minimum) |
| Max Hours | Number | Ceiling on session length — clamps Default Duration and any active session if lowered |
| Time Remaining | Sensor | Minutes until the current session expires |
| ForwardAuth URL | Sensor | The `/auth/<gate_id>` URL to wire into Traefik |
| Add 1 Hour | Button | Extends the current session by one hour (or starts a fresh 1-hour session if off) |
| Set to Max | Button | Starts a session at exactly the gate's configured Max Hours, from now |

## Installation via HACS

1. Add this repository as a custom HACS repository (Integrations category):
   `https://github.com/gromlab/ha-traefik-gate`
2. Install **Traefik Gate** from HACS.
3. Restart Home Assistant.
4. Add the integration via **Settings → Integrations → Add Integration → Traefik Gate** — this step only sets the ForwardAuth listen port. The port can be changed later via **Settings → Integrations → Traefik Gate → Configure**, without removing and re-adding anything.

## Setting up a gate

1. On the Traefik Gate integration page, add a new gate (gates appear as HA "services"/subentries on the integration's card).
2. Fill in a name, default session duration, and max hours.
3. Once created, find the gate's **ForwardAuth URL** sensor for its `/auth/<gate_id>` address.
4. Add that URL to a Traefik ForwardAuth middleware pointed at your Home Assistant host — this integration produces the URL but does not touch Traefik's config itself, so this step is manual:

```yaml
http:
  middlewares:
    <gate-name>-gate:
      forwardAuth:
        address: "http://<HA_HOST>:<port>/auth/<gate_id>"
        trustForwardHeader: true
```

Replace `<HA_HOST>` with your Home Assistant VM's hostname or IP address.

### Renaming a gate is not supported

A gate's name is fixed at creation and cannot be edited afterward — only its Default Duration and Max Hours can be changed. This is deliberate: the gate's internal ID (used in its entity IDs and its `/auth/<gate_id>` URL) is derived from the name at creation time and never changes, so allowing a rename would either break existing entity IDs and the Traefik URL, or leave the display name mismatched from the URL. **To rename a gate, delete it and create a new one with the desired name.** This generates a new `/auth/<gate_id>` URL, so you'll need to re-point the Traefik ForwardAuth middleware for that gate at the new address — the same manual step required when setting up any new gate.

## Upgrading from an earlier install

If your existing install has the two original hardcoded gates (Protected, Plex), they migrate automatically — no action needed. Their entity IDs and ForwardAuth URLs (`/auth/protected`, `/auth/plex`) stay exactly the same, so no Traefik config changes are required for them. Only gates added after upgrading need new Traefik middleware entries.

One behavior change to be aware of: Plex's Default Duration number previously stepped in 24-hour increments (minimum 24 hours). After upgrading, it steps in 1-hour increments like every other gate, since duration granularity is no longer configurable per gate — it's a global 1-hour floor and step for all gates.
