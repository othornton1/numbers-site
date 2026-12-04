# Signing people in with Cloudflare Access

How it works: Cloudflare Access sits in front of the site. Visitors log in on Cloudflare's page (one-time email code, Google,
Microsoft, ...). For every request Cloudflare adds a **signed token** (`Cf-Access-Jwt-Assertion`) holding the verified email.
The app checks the token's signature, audience and expiry (a plain email header is never trusted), then looks the email up in
the organisation database:

* **Zone leader**: the email is in `mission_organization.missionaries` and its `leadership` JSON (an array of objects) has an entry with `"scope": "zone"` and a `role_id` in `ZL_ROLE_IDS` (default `2`). The entry's `scope_id` is the zone's `org_node.id`.
* **Admin**: the missionary's `area_id` (an `org_node` id) is in `ADMIN_AREA_IDS`. Sees and edits every zone and the debug pages.
* Anyone else who gets past Cloudflare sees an "Access denied" page naming their email.

Permissions are re-read every `ACCESS_CACHE_SECONDS` (60), so removing someone from the directory cuts their access within a minute.

> The Cloudflare dashboard is renamed and rearranged now and then. Menu names below are the current ones; if one has moved, the
> Cloudflare docs pages "Create a remotely-managed tunnel" and "Self-hosted public application" cover the same steps.

## 1. Publish the site through a Cloudflare Tunnel (recommended)
A tunnel lets the container talk *out* to Cloudflare, so nothing is exposed and the app can stay on `127.0.0.1`.
1. Your domain must be on Cloudflare. In the **Zero Trust** dashboard (one.dash.cloudflare.com), go to **Networks → Tunnels → Create a tunnel** (type *Cloudflared*), name it.
2. Run the install command it shows, inside the LXC container (installs `cloudflared` as a service).
3. Add a **public hostname**, for example `numbers.example.org`, service type **HTTP**, URL `localhost:3000` (your `PORT`).
4. Keep `HOST=127.0.0.1` in `.env`. Do not open the port on any firewall.

(No tunnel? Use a normal DNS record plus a reverse proxy, and make sure only Cloudflare's addresses can reach the origin. The token check still protects the API, but the tunnel is simpler and safer.)

## 2. Create the Access application
1. **Access controls → Applications → Add an application → Self-hosted**.
2. Name it; set a **session duration** (for example 24 hours); add the **same public hostname** as above (whole site, no path).
3. **Policies**: add one policy, action **Allow**. Start strict, for example *Include → Emails ending in* your organisation's domain, or a list of specific emails. (Anything not allowed is blocked by default.)
   The database decides what each person may do, so this rule only decides who can *reach* the site.
4. **Login methods**: pick an identity provider. **One-time PIN** works with any email address and proves the person controls it, which is exactly what the database lookup needs. Google/Microsoft logins also work if their email matches the directory.
5. Save. Then open the application again and copy the **Application Audience (AUD) tag**. Also note your **team domain** (`yourteam.cloudflareaccess.com`, shown in Zero Trust **Settings → General** and in the login page address).

## 3. Configure the app (`.env`)
```
AUTH_MODE=cloudflare
CF_ACCESS_TEAM_DOMAIN=yourteam.cloudflareaccess.com
CF_ACCESS_AUD=<the AUD tag>
ORG_SCHEMA=mission_organization   ORG_MISSIONARIES_TABLE=missionaries     # the defaults
ZL_ROLE_IDS=2
ADMIN_AREA_IDS=<area id>,<area id>
DEBUG=0
DEBUG_ENDPOINTS=0          # or 1: the debug pages are admin-only in this mode
SESSION_HTTPS_ONLY=1
```
Give the database login `SELECT` on `mission_organization.missionaries`, `public.org_node` and `public.org_edge` too (see `docs/DEPLOY.md`). Restart: `systemctl restart numbers-site`. `DEBUG=0` is
safe now because template logins don't exist in this mode.

## 4. Check it works
1. Open `https://numbers.example.org` in a private window: you should get Cloudflare's login page, then the portal. A zone leader sees only their zone(s); an admin sees a zone switcher.
2. Log in with an email that is **not** in the directory (or not a zone leader): you should see "Access denied for ...".
3. On the server: `curl -i http://127.0.0.1:3000/api/session` must answer **401** ("no Cloudflare Access token"). If it returns data, the app is not in cloudflare mode.
4. As an admin, open `/api/debug/mapping` and `/api/debug/form` to confirm zones, stakes and form questions are found.

## Good to know
* **Sign out** goes to `/cdn-cgi/access/logout`. To kick someone out immediately: Zero Trust → *Users* → revoke their session (the app itself notices within `ACCESS_CACHE_SECONDS`).
* **Several hostnames** (for example the NiceGUI site and this one) = several Access applications = several AUD tags: `CF_ACCESS_AUD=tag1,tag2`.
* **Service tokens** (machine logins) carry no email, so the app rejects them on purpose.
* **Clocks**: tokens expire; keep the container's clock correct (NTP). A 30-second tolerance is allowed.
* **Writes** are rejected unless the request's `Origin` matches the site's `Host`. The tunnel passes the public hostname through by default; don't override the "HTTP Host Header" setting to something else.

## Troubleshooting
| You see | Likely cause |
|---|---|
| 401 "no Cloudflare Access token" in the browser | the hostname is not covered by the Access application, or you are using the origin address directly |
| 401 "token was rejected" | wrong `CF_ACCESS_AUD` or `CF_ACCESS_TEAM_DOMAIN`, or the clock is off |
| 503 "Cannot reach Cloudflare" | the container cannot fetch `https://<team>.cloudflareaccess.com/cdn-cgi/access/certs` (DNS/firewall) |
| "Access denied": not in the directory | the email Cloudflare verified differs from the one in the missionaries table (compared case-insensitively) |
| "Access denied": not a zone leader | no `leadership` entry with scope `zone` and a role id in `ZL_ROLE_IDS`, and area not in `ADMIN_AREA_IDS` |
| Signed in but "no zone in the portal matches" | the `scope_id` is not the `id` of a ZONE row in `org_node` (a zone with no areas that have units still exists, but is empty); see `/api/debug/mapping` |
