from datetime import datetime, timedelta, timezone

import jwt

from app.config import get_settings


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



def test_local_demo_session_creates_user_and_returns_valid_token(client):
    from app.database import SessionLocal
    from app.models import User

    response = client.post("/api/auth/demo-session")
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["role"] == "USER"
    assert me.json()["email"] == "nextpay-demo@local.invalid"
    with SessionLocal() as db:
        demo_users = db.query(User).filter_by(email="nextpay-demo@local.invalid").all()
        assert len(demo_users) == 1
        assert demo_users[0].role == "USER"


def test_local_demo_session_reuses_single_existing_user_and_their_records(client):
    from app.database import SessionLocal
    from app.models import User

    headers = register_and_login(client, email="existing-user@example.com")
    response = client.post("/api/auth/demo-session")
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "existing-user@example.com"
    with SessionLocal() as db:
        assert db.query(User).count() == 1
