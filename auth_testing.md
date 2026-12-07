# Testing: Emergent-managed Clerk (web)
On preview the app uses Clerk's development instance. Clerk bot protection blocks sign-up/password sign-in from headless browsers — expected, not a bug. Do not rewrite auth.

Backend signed-in calls: create a test user + session token with CLERK_SECRET_KEY from the backend process environment (e.g. read /proc/<uvicorn pid>/environ; never print it, never open backend/.env). Always send a User-Agent header to api.clerk.com.
  POST https://api.clerk.com/v1/users {"email_address":["jane+clerk_test@example.com"],"password":"Test-pass-12345!","skip_password_checks":true}
  POST /v1/sessions {"user_id": ...}
  POST /v1/sessions/{id}/tokens {"expires_in_seconds":600} -> jwt
  curl -H "Authorization: Bearer $jwt" $REACT_APP_BACKEND_URL/api/me -> 200; without -> 401

UI signed-in: POST /v1/sign_in_tokens {"user_id":..., "expires_in_seconds":600} -> token; open <preview>/sign-in?__clerk_ticket=<token>
  fallback in page: const si = await window.Clerk.client.signIn.create({strategy:"ticket", ticket}); await window.Clerk.setActive({session: si.createdSessionId});
Roles: set role ("citizen"|"rescue"|"administrator") and "env":"preview" directly in the MongoDB `users` collection (DB from DB_NAME, MONGO_URL mongodb://localhost:27017). Record test users in /app/memory/test_credentials.md.
+clerk_test emails get verification code 424242.
