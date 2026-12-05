"""Mint a hand-off token the way the zone-leader sign-in service would, for trying AUTH_MODE=gateway by hand.
   python tools/make_token.py --scope 500000005 --id 700123 --secret <GATEWAY_SECRET> --url http://127.0.0.1:8000
Prints the callback link. Open it in a browser; it is only valid for --minutes."""
import argparse
import time

import jwt

ap = argparse.ArgumentParser()
ap.add_argument("--id", default="700123", help="missionary id (claim: sub)")
ap.add_argument("--scope", default="", help="zone id(s), comma separated (claim: scope)")
ap.add_argument("--admin", action="store_true", help="admin: sees every zone")
ap.add_argument("--name", default=""); ap.add_argument("--email", default="")
ap.add_argument("--secret", required=True, help="GATEWAY_SECRET (HS256)")
ap.add_argument("--url", default="http://127.0.0.1:8000", help="address of the site")
ap.add_argument("--minutes", type=float, default=5)
a = ap.parse_args()
claims = {"sub": a.id, "exp": int(time.time() + a.minutes * 60)}
if a.scope: claims["scope"] = a.scope
if a.admin: claims["admin"] = True
if a.name: claims["name"] = a.name
if a.email: claims["email"] = a.email
print(f"{a.url.rstrip('/')}/api/auth/callback?token={jwt.encode(claims, a.secret, algorithm='HS256')}")
