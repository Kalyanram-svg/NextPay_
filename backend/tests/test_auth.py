from datetime import datetime, timedelta, timezone

import jwt

from app.config import get_settings
from tests.conftest import register_and_login


def test_public_registration_and_demo_session_are_disabled_by_default(client):
    r = client.post("/api/auth/register", json={"email": "bob@example.com", "password": "Password123", "full_name": "Bob"})
    assert r.status_code == 404
    d = client.post("/api/auth/demo-session")
    assert d.status_code == 404


def test_admin_or_internal_login_and_me_still_work(client):
    headers = register_and_login(client, email="bob@example.com", password="Password123", full_name="Bob")
    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200 and me.json()["full_name"] == "Bob"
    assert client.post("/api/auth/login", json={"email": "bob@example.com", "password": "wrong-pass"}).status_code == 401


def test_auth_me_requires_valid_unexpired_token(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401
    s = get_settings()
    expired = jwt.encode({"sub": "1", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)}, s.JWT_SECRET_KEY, algorithm="HS256")
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


def test_public_dashboard_routes_work_without_authentication(client):
    assert client.get("/api/predictions").status_code == 200
    assert client.get("/api/bulk-uploads").status_code == 200
    assert client.get("/api/analytics/summary").status_code == 200
    assert client.get("/api/watchlist").status_code == 200
    assert client.get("/api/disputes").status_code == 200


def test_change_password_and_logout(client):
    headers = register_and_login(client, email="alice@example.com", password="Password123")
    assert client.post("/api/auth/change-password", headers=headers,
                       json={"current_password": "bad", "new_password": "NewPassword123"}).status_code == 400
    assert client.post("/api/auth/change-password", headers=headers,
                       json={"current_password": "Password123", "new_password": "NewPassword123"}).status_code == 204
    assert client.post("/api/auth/login", json={"email": "alice@example.com", "password": "NewPassword123"}).status_code == 200
    assert client.post("/api/auth/logout", headers=headers).status_code == 204
