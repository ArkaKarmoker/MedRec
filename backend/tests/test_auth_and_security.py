import pytest


@pytest.mark.asyncio
async def test_csrf_enforced_on_mutating_cookie_endpoints(auth_client):
    client, _user, _pw, csrf = auth_client
    # Remove X-CSRF-Token header — cookie-authenticated POST must be rejected with 403!
    client.headers.pop("X-CSRF-Token", None)
    blocked = await client.post("/api/v1/sessions", json={"title": "Should Fail"})
    assert blocked.status_code == 403

    # Restore valid CSRF token -> succeeds
    client.headers["X-CSRF-Token"] = csrf
    ok = await client.post("/api/v1/sessions", json={"title": "Valid CSRF Chat"})
    assert ok.status_code == 201


@pytest.mark.asyncio
async def test_preferences_password_change_and_logout_all(auth_client):
    client, user, password, _csrf = auth_client

    # Update theme & Bangla language preference
    pref = await client.patch(
        "/api/v1/auth/preferences",
        json={"theme_preference": "dark", "language_preference": "bn"},
    )
    assert pref.status_code == 200
    assert pref.json()["theme_preference"] == "dark"
    assert pref.json()["language_preference"] == "bn"

    # Change password (rotates JWT + CSRF cookie)
    new_pw = "UpdatedStrongPass99!"
    ch = await client.post(
        "/api/v1/auth/change-password",
        json={"current_password": password, "new_password": new_pw},
    )
    assert ch.status_code == 200
    assert "csrf_token" in ch.json()
    client.headers["X-CSRF-Token"] = ch.json()["csrf_token"]

    # Save current access cookie before logout-all
    old_access = client.cookies.get("medrec_access_token")
    assert old_access

    # Logout all devices increments token_version -> revokes old JWT!
    lo = await client.post("/api/v1/auth/logout-all")
    assert lo.status_code == 200

    # Attempt to reuse old JWT via Authorization Bearer -> must fail 401!
    revoked = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {old_access}"},
    )
    assert revoked.status_code == 401

    # Sign back in with new password so fixture teardown can delete account cleanly
    relogin = await client.post(
        "/api/v1/auth/login",
        json={"email": user["email"], "password": new_pw},
    )
    assert relogin.status_code == 200
    client.headers["X-CSRF-Token"] = relogin.json()["csrf_token"]


@pytest.mark.asyncio
async def test_security_headers_and_production_jwt_guard(client):
    from app.core.config import Settings
    from app.main import validate_production_security

    resp = await client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert resp.headers.get("x-frame-options") == "DENY"
    assert resp.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert "permissions-policy" in resp.headers

    # Production fail-fast guard rejects default/short secrets
    with pytest.raises(RuntimeError):
        validate_production_security(
            Settings(app_env="production", jwt_secret_key="dev-only-insecure-secret-key-min-32")
        )
    # Strong random secret passes cleanly
    validate_production_security(
        Settings(app_env="production", jwt_secret_key="a" * 48, cookie_secure=True)
    )


@pytest.mark.asyncio
async def test_upload_magic_bytes_and_oversize_protection(auth_client):
    client, _user, _pw, _csrf = auth_client

    # Spoofed JPEG (plain HTML/text bytes claiming image/jpeg) must be rejected 400
    spoof_img = await client.post(
        "/api/v1/media/scan-image",
        files={"file": ("evil.jpg", b"<html><script>alert(1)</script></html>", "image/jpeg")},
    )
    assert spoof_img.status_code == 400
    assert "invalid" in spoof_img.json()["detail"].lower()

    # Spoofed audio file must be rejected 400
    spoof_audio = await client.post(
        "/api/v1/media/transcribe",
        files={"file": ("fake.webm", b"not-a-real-audio-stream-payload", "audio/webm")},
    )
    assert spoof_audio.status_code == 400

    # Oversized upload (> 8 MB) must be rejected immediately with 413
    big_jpeg = b"\xff\xd8\xff\xe0" + (b"\x00" * (8 * 1024 * 1024 + 1024))
    oversized = await client.post(
        "/api/v1/media/scan-image",
        files={"file": ("huge.jpg", big_jpeg, "image/jpeg")},
    )
    assert oversized.status_code == 413


@pytest.mark.asyncio
async def test_proxy_ip_extraction_and_memory_rate_limiter():
    from starlette.requests import Request

    from app.api.deps import get_client_ip
    from app.core.redis import _memory_check_rate_limit

    scope_cf = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": [(b"cf-connecting-ip", b"203.0.113.42"), (b"x-forwarded-for", b"198.51.100.1")],
        "client": ("127.0.0.1", 12345),
    }
    assert get_client_ip(Request(scope_cf)) == "203.0.113.42"

    scope_xff = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": [(b"x-forwarded-for", b"198.51.100.7, 10.0.0.1")],
        "client": ("127.0.0.1", 12345),
    }
    assert get_client_ip(Request(scope_xff)) == "198.51.100.7"

    # In-memory fallback limiter enforces limits and returns Retry-After
    k = "test:rl:fallback:unit"
    a1, r1, _ = _memory_check_rate_limit(k, max_requests=2, window_seconds=30)
    a2, r2, _ = _memory_check_rate_limit(k, max_requests=2, window_seconds=30)
    a3, r3, retry = _memory_check_rate_limit(k, max_requests=2, window_seconds=30)
    assert (a1, r1) == (True, 1)
    assert (a2, r2) == (True, 0)
    assert (a3, r3) == (False, 0)
    assert retry >= 1


@pytest.mark.asyncio
async def test_demo_sandbox_curated_history_restrictions_and_auto_reset(client):
    from app.core.database import AsyncSessionLocal
    from app.services.demo_sandbox import CURATED_DEMO_TITLES, reset_demo_sandbox

    # 1. Demo login ensures curated showcase chats exist
    login_resp = await client.post("/api/v1/auth/demo-login")
    assert login_resp.status_code == 200
    csrf = login_resp.json()["csrf_token"]
    client.headers["X-CSRF-Token"] = csrf

    sess_resp = await client.get("/api/v1/sessions")
    assert sess_resp.status_code == 200
    sessions = sess_resp.json()
    curated = [s for s in sessions if s["is_pinned"] and s["title"] in CURATED_DEMO_TITLES]
    assert len(curated) == 3

    curated_id = curated[0]["id"]
    detail_resp = await client.get(f"/api/v1/sessions/{curated_id}")
    assert detail_resp.status_code == 200
    assert len(detail_resp.json()["messages"]) == 2
    assert len(detail_resp.json()["messages"][1]["medicine_cards"]) >= 1

    # 2. Demo restrictions block vandalism & spam
    assert (
        await client.patch("/api/v1/auth/preferences", json={"first_name": "Hacker"})
    ).status_code == 403
    assert (await client.post(f"/api/v1/sessions/{curated_id}/share")).status_code == 403
    assert (await client.get("/api/v1/sessions/export")).status_code == 403
    assert (await client.delete("/api/v1/sessions/all")).status_code == 403
    assert (await client.delete(f"/api/v1/sessions/{curated_id}")).status_code == 403
    assert (
        await client.patch(f"/api/v1/sessions/{curated_id}/rename", json={"title": "Spam"})
    ).status_code == 403

    # Demo cannot post public medicine reviews
    dir_resp = await client.get("/api/v1/medicines/directory", params={"page_size": 5})
    brand_id = dir_resp.json()["items"][0]["id"]
    rev_block = await client.post(
        f"/api/v1/reviews/brand/{brand_id}",
        json={"rating": 5.0, "comment": "Demo spam review should be blocked"},
    )
    assert rev_block.status_code == 403

    # 3. Visitor CAN create a custom chat, and forced sandbox reset wipes it + restores 3 curated
    extra = await client.post("/api/v1/sessions", json={"title": "Temporary Visitor Chat"})
    assert extra.status_code == 201
    extra_id = extra.json()["id"]

    async with AsyncSessionLocal() as db:
        did_reset = await reset_demo_sandbox(db, force=True)
        assert did_reset is True

    after_reset = (await client.get("/api/v1/sessions")).json()
    assert len(after_reset) == 3
    assert all(s["id"] != extra_id for s in after_reset)
    assert {s["title"] for s in after_reset} == set(CURATED_DEMO_TITLES)
