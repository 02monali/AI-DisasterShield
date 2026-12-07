# Helper: mint one-time Clerk sign-in tickets for recorded test users -> /tmp/clerk_tickets.json (secret not printed)
import json
import urllib.request

from dotenv import dotenv_values

SK = dotenv_values("/app/backend/.env")["CLERK_SECRET_KEY"]
users = json.load(open("/tmp/clerk_test_users.json"))
out = {}
for role, u in users.items():
    req = urllib.request.Request("https://api.clerk.com/v1/sign_in_tokens", data=json.dumps({"user_id": u["id"], "expires_in_seconds": 900}).encode(),
                                 method="POST", headers={"Authorization": "Bearer " + SK, "Content-Type": "application/json", "User-Agent": "emergent-test"})
    out[role] = json.load(urllib.request.urlopen(req))["token"]
json.dump(out, open("/tmp/clerk_tickets.json", "w"))
print({k: v[:12] + "..." for k, v in out.items()})
