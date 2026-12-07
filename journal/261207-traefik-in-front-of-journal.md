# 2026-12-07 — Traefik in front of journal

> Purpose: why the webapp's nginx now trusts Traefik's address for CF-Connecting-IP.

## 1. Change

The infra repo (`proxmox-setup`) moves `journal.` from a direct tunnel route (cloudflared to
`192.168.2.105:8402`) to Traefik, like the other public demos. Two reasons, both from that repo's
site-analytics run: the route gets Traefik's per-visitor rate limit and its tunnel-only allowlist,
and Traefik's access log, now carrying the User-Agent, feeds a "Site visitors" dashboard that counts
every showcase app from one source.

## 2. Why nginx had to change first

nginx sets the visitor's address from `CF-Connecting-IP` only for requests from a trusted proxy.
The list held the cloudflared host alone, so through Traefik every visitor would share Traefik's
address and one bucket in each `limit_req` zone. `192.168.2.108` is now trusted. Traefik's journal
router admits only the tunnel, so a LAN client cannot reach nginx through Traefik with a forged
header. The cloudflared addresses stay, so pointing the tunnel back at `:8402` is a rollback with no
image change.

## 3. Order

This image must be live before the infra repo points the tunnel at Traefik. Checked locally: `nginx -t`
passes on `nginx:alpine`.
