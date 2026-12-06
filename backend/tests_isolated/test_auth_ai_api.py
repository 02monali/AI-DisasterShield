import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from backend import authz, clerk_auth, server


def test_local_jwt_verification_rejects_wrong_issuer_and_azp(monkeypatch):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()

    class SigningKey:
        key = public_key

    class LocalJwks:
        def get_signing_key_from_jwt(self, _token):
            return SigningKey()

    monkeypatch.setattr(clerk_auth, "_jwks_client", lambda _secret: LocalJwks())
    now = int(time.time())
    claims = {"sub": "isolated-user", "sid": "isolated-session", "iat": now, "exp": now + 120}
    wrong_issuer = jwt.encode({**claims, "iss": "https://wrong.invalid"}, private_key, algorithm="RS256")
    with pytest.raises(Exception) as issuer_error:
        clerk_auth.verify_session_token(wrong_issuer)
    assert issuer_error.value.status_code == 401
    wrong_azp = jwt.encode({**claims, "iss": clerk_auth._expected_issuer(), "azp": "https://wrong.invalid"}, private_key, algorithm="RS256")
    with pytest.raises(Exception) as azp_error:
        clerk_auth.verify_session_token(wrong_azp)
    assert azp_error.value.status_code == 401


def test_api_security_and_minimal_health(isolated_app):
    env = isolated_app
    assert env["client"].get("/api/health").json() == {"status": "operational"}
    allowed = server.cors_origins[0]
    preflight = {"Origin": allowed, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type"}
    trusted = env["client"].options("/api/incidents", headers=preflight)
    assert trusted.headers.get("access-control-allow-origin") == allowed
    foreign = env["client"].options("/api/incidents", headers={**preflight, "Origin": "https://wrong.invalid"})
    assert foreign.headers.get("access-control-allow-origin") is None


def test_first_login_owner_provisioning_uses_verified_identity(isolated_app, monkeypatch):
    env = isolated_app
    monkeypatch.setenv("ADMIN_EMAIL", "owner@isolated.test")
    monkeypatch.setattr(authz, "fetch_clerk_identity", lambda _uid: {"email": "owner@isolated.test", "name": "Owner Test", "verified": True})
    current_member, _, _ = authz.configure_authz(env["db"])
    member = env["run"](current_member({"user_id": "isolated-first-owner"}))
    assert member["role"] == "administrator"
    stored = env["run"](env["db"].users.find_one({"user_id": "isolated-first-owner"}, {"_id": 0}))
    assert stored["role"] == "administrator" and stored["email"] == "owner@isolated.test"


def test_ai_assistant_stream_and_history_with_local_model(isolated_app, monkeypatch):
    env = isolated_app

    class Delta:
        def __init__(self, content):
            self.content = content

    class Done:
        pass

    class FakeChat:
        def __init__(self, **_kwargs):
            pass

        def with_model(self, *_args):
            return self

        async def stream_message(self, _message):
            yield Delta("Use verified local guidance and move to higher ground.")
            yield Done()

    monkeypatch.setattr(server, "LlmChat", FakeChat)
    monkeypatch.setattr(server, "TextDelta", Delta)
    monkeypatch.setattr(server, "StreamDone", Done)
    response = env["client"].post("/api/assistant/chat", headers=env["headers"]("citizen"), json={"message": "How do I prepare for floodwater?", "language": "en", "conversation_id": "isolated-chat"})
    assert response.status_code == 200 and '"done": true' in response.text
    history = env["client"].get("/api/assistant/history", headers=env["headers"]("citizen"))
    assert history.status_code == 200 and len(history.json()) == 2