from datetime import datetime, timedelta, timezone

import jwt

from app.config import get_settings
from tests.conftest import register_and_login


def test_register_login_me(client):
    r = client.post("/api/auth/register", json={"email": "Bob@Example.com", "password": "Password123", "full_name": "Bob"})
    assert r.status_code == 201 and r.json()["email"] == "bob@example.com"
    assert "password" not in r.text
    r = client.post("/api/auth/login", json={"email": "bob@example.com", "password": "Password123"})
    token = r.json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200 and me.json()["full_name"] == "Bob"


def test_password_stored_as_argon2_hash(client):
    from app.database import SessionLocal
    from app.models import User
    client.post("/api/auth/register", json={"email": "h@example.com", "password": "Password123"})
    with SessionLocal() as db:
        u = db.query(User).filter_by(email="h@example.com").one()
        assert u.password_hash.startswith("$argon2") and "Password123" not in u.password_hash


def test_duplicate_email_and_bad_login(client):
    client.post("/api/auth/register", json={"email": "d@example.com", "password": "Password123"})
    assert client.post("/api/auth/register", json={"email": "d@example.com", "password": "Password123"}).status_code == 409
    assert client.post("/api/auth/login", json={"email": "d@example.com", "password": "wrong-pass"}).status_code == 401


def test_validation_short_password_and_bad_email(client):
    assert client.post("/api/auth/register", json={"email": "x@example.com", "password": "short"}).status_code == 422
    assert client.post("/api/auth/register", json={"email": "not-an-email", "password": "Password123"}).status_code == 422


def test_protected_routes_require_valid_unexpired_token(client):
    assert client.get("/api/predictions").status_code == 401
    assert client.get("/api/predictions", headers={"Authorization": "Bearer garbage"}).status_code == 401
    s = get_settings()
    expired = jwt.encode({"sub": "1", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)}, s.JWT_SECRET_KEY, algorithm="HS256")
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


def test_change_password_and_logout(client, auth):
    assert client.post("/api/auth/change-password", headers=auth,
                       json={"current_password": "bad", "new_password": "NewPassword123"}).status_code == 400
    assert client.post("/api/auth/change-password", headers=auth,
                       json={"current_password": "Password123", "new_password": "NewPassword123"}).status_code == 204
    assert client.post("/api/auth/login", json={"email": "alice@example.com", "password": "NewPassword123"}).status_code == 200
    assert client.post("/api/auth/logout", headers=auth).status_code == 204



def test_demo_session_creates_unique_visitor_and_returns_valid_token(client):
    from app.database import SessionLocal
    from app.models import User
    import re

    response = client.post("/api/auth/demo-session")
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["role"] == "USER"
    assert re.fullmatch(r"visitor-[0-9a-f]{64}@demo\.nextpay\.invalid", me.json()["email"])
    with SessionLocal() as db:
        demo_users = db.query(User).filter_by(email=me.json()["email"]).all()
        assert len(demo_users) == 1
        assert demo_users[0].role == "USER"
        assert demo_users[0].is_demo is True
        assert demo_users[0].is_active is True
        assert demo_users[0].last_activity_at is not None
        assert demo_users[0].password_hash.startswith("$argon2")


def test_each_demo_session_gets_a_different_user_and_never_reuses_registered_accounts(client):
    from app.database import SessionLocal
    from app.models import User

    register_and_login(client, email="existing-user@example.com")
    first = client.post("/api/auth/demo-session")
    second = client.post("/api/auth/demo-session")
    assert first.status_code == second.status_code == 200
    first_user = client.get("/api/auth/me", headers={"Authorization": f"Bearer {first.json()['access_token']}"}).json()
    second_user = client.get("/api/auth/me", headers={"Authorization": f"Bearer {second.json()['access_token']}"}).json()
    assert first_user["id"] != second_user["id"]
    assert first_user["email"] != second_user["email"]
    assert "existing-user@example.com" not in {first_user["email"], second_user["email"]}
    with SessionLocal() as db:
        assert db.query(User).filter_by(email="existing-user@example.com").one().is_demo is False


def test_demo_mode_disabled_returns_404(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "DEMO_MODE_ENABLED", False)
    assert client.post("/api/auth/demo-session").status_code == 404
