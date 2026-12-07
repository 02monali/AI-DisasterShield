# Helper: mint backend session JWTs (no azp) + sign-in tickets for the 3 test users -> /tmp/clerk_ui_auth.json (secret not printed)
import json
import urllib.request

from dotenv import dotenv_values

SK = dotenv_values("/app/backend/.env")["CLERK_SECRET_KEY"]
USERS = {"citizen": "user_3N7zNPFYKWOEheCxKjqqOKGAeU1", "administrator": "user_3N7zNN00Me3cBLZVzXWwc2KhV48", "rescue": "user_3N80OQYaQ8NZV3dMXTSu7m9I2o5"}


def bapi(path, body):
    req = urllib.request.Request("https://api.clerk.com/v1" + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + SK, "Content-Type": "application/json", "User-Agent": "emergent-test"})
    return json.load(urllib.request.urlopen(req))


out = {}
for role, uid in USERS.items():
    s = bapi("/sessions", {"user_id": uid})
    out[role] = {"jwt": bapi(f"/sessions/{s['id']}/tokens", {"expires_in_seconds": 1800})["jwt"],
                 "ticket": bapi("/sign_in_tokens", {"user_id": uid, "expires_in_seconds": 900})["token"]}
json.dump(out, open("/tmp/clerk_ui_auth.json", "w"))
print("ok", list(out))
