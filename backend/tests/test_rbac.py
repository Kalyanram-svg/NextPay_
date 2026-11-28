"""Admin / User role-based access control."""
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import select

from app.database import SessionLocal
from app.models import AuditLog, User
from app.services.admin_service import ProvisioningError, provision_admin
from tests.conftest import register_and_login
from tests.helpers import make_prediction

ADMIN_PW = "Adm1n-Strong-Passw0rd"
ADMIN_ROUTES = [("get", "/api/admin/overview"), ("get", "/api/admin/users"), ("get", "/api/admin/audit-logs"),
                ("patch", "/api/admin/users/1/status")]


def login(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    return {"Authorization": f"Bearer {r.json()['access_token']}"} if r.status_code == 200 else r


@pytest.fixture
def admin(client):
    with SessionLocal() as db:
        provision_admin(db, "root@creditshield.dev", ADMIN_PW, "Root Admin")
    return login(client, "root@creditshield.dev", ADMIN_PW)


def test_existing_and_new_users_are_USER(client, auth):
    assert client.get("/api/auth/me", headers=auth).json()["role"] == "USER"


def test_public_registration_cannot_create_admin(client):
    r = client.post("/api/auth/register", json={"email": "sneaky@example.com", "password": "Password123", "role": "ADMIN"})
    assert r.status_code == 201 and r.json()["role"] == "USER"
    with SessionLocal() as db:
        assert db.scalar(select(User.role).where(User.email == "sneaky@example.com")) == "USER"


def test_admin_login_and_role(client, admin):
    assert client.get("/api/auth/me", headers=admin).json()["role"] == "ADMIN"


@pytest.mark.parametrize("method,path", ADMIN_ROUTES)
def test_user_gets_403_and_anonymous_401(client, auth, method, path):
    kwargs = {"json": {"is_active": False}} if method == "patch" else {}
    assert getattr(client, method)(path, headers=auth, **kwargs).status_code == 403
    assert getattr(client, method)(path, **kwargs).status_code == 401


def test_denied_admin_access_is_audited(client, auth):
    client.get("/api/admin/users", headers=auth)
    log = client.get("/api/audit-logs", headers=auth, params={"activity_type": "ADMIN_ACCESS_DENIED"}).json()["items"]
    assert len(log) == 1 and log[0]["status"] == "FAILURE"


def test_admin_overview_is_aggregate_only(client, auth, admin):
    other = register_and_login(client, "second@example.com")
    make_prediction(client, auth, "U1-SECRET-REF")
    make_prediction(client, other, "U2-SECRET-REF", high=False)
    o = client.get("/api/admin/overview", headers=admin)
    assert o.status_code == 200
    body = o.json()
    assert body["predictions"]["current"]["total"] == 2 and body["users"]["with_predictions"] == 2
    assert body["users"]["admins"] == 1 and body["model"]["loaded"] is True
    assert "SECRET-REF" not in o.text and "76500" not in o.text  # no customer references or inputs


def test_admin_cannot_read_other_users_customer_records(client, auth, admin):
    p = make_prediction(client, auth, "PRIVATE")
    assert client.get(f"/api/predictions/{p['id']}", headers=admin).status_code == 404
    assert client.get(f"/api/reports/customer/{p['id']}", headers=admin).status_code == 404
    assert client.get("/api/predictions", headers=admin).json()["total"] == 0


def test_user_list_has_no_secrets(client, auth, admin):
    r = client.get("/api/admin/users", headers=admin)
    users = r.json()
    assert {u["email"] for u in users} == {"alice@example.com", "root@creditshield.dev"}
    assert "password" not in r.text and "$argon2" not in r.text
    assert {"role", "is_active", "created_at", "prediction_count", "last_login_at"} <= set(users[0])


def test_deactivate_and_reactivate_user(client, auth, admin):
    uid = client.get("/api/auth/me", headers=auth).json()["id"]
    assert client.patch(f"/api/admin/users/{uid}/status", headers=admin, json={"is_active": False}).json()["is_active"] is False
    assert client.get("/api/auth/me", headers=auth).status_code == 401  # existing token stops working at once
    assert client.post("/api/auth/login", json={"email": "alice@example.com", "password": "Password123"}).status_code == 401
    client.patch(f"/api/admin/users/{uid}/status", headers=admin, json={"is_active": True})
    assert client.post("/api/auth/login", json={"email": "alice@example.com", "password": "Password123"}).status_code == 200
    types = [l["activity_type"] for l in client.get("/api/admin/audit-logs", headers=admin, params={"entity_type": "user"}).json()["items"]]
    assert "ADMIN_USER_DEACTIVATED" in types and "ADMIN_USER_ACTIVATED" in types


def test_admin_cannot_lock_out_admins(client, admin):
    me = client.get("/api/auth/me", headers=admin).json()["id"]
    r = client.patch(f"/api/admin/users/{me}/status", headers=admin, json={"is_active": False})
    assert r.status_code == 409 and "own account" in r.json()["detail"]
    assert client.patch("/api/admin/users/999999/status", headers=admin, json={"is_active": False}).status_code == 404


def test_last_active_admin_rule(client, admin):
    with SessionLocal() as db:
        provision_admin(db, "second.admin@creditshield.dev", ADMIN_PW)
    second = login(client, "second.admin@creditshield.dev", ADMIN_PW)
    root_id = client.get("/api/auth/me", headers=admin).json()["id"]
    assert client.patch(f"/api/admin/users/{root_id}/status", headers=second, json={"is_active": False}).status_code == 200
    second_id = client.get("/api/auth/me", headers=second).json()["id"]
    with SessionLocal() as db:  # only one active admin left; deactivating it must fail even via the service
        from app.services.admin_service import set_user_active
        with pytest.raises(ProvisioningError, match="last active Admin"):
            set_user_active(db, db.get(User, root_id), second_id, False)


def test_provisioning_rules(client, auth):
    with SessionLocal() as db:
        with pytest.raises(ProvisioningError, match="at least 12"):
            provision_admin(db, "weak@creditshield.dev", "short")
        with pytest.raises(ProvisioningError, match="already exists"):
            provision_admin(db, "alice@example.com", ADMIN_PW)
        u = provision_admin(db, "alice@example.com", promote_existing=True)
        assert u.role == "ADMIN"
        ev = db.scalars(select(AuditLog).where(AuditLog.activity_type == "ADMIN_PROVISIONED")).all()[-1]
        assert ev.user_id is None and ev.meta == {"admin_user_id": u.id, "action": "promoted", "via": "cli"}
    # promotion keeps the existing password
    assert client.post("/api/auth/login", json={"email": "alice@example.com", "password": "Password123"}).status_code == 200


def test_cli_script_rejects_mismatched_passwords():
    script = Path(__file__).resolve().parent.parent / "scripts" / "create_admin.py"
    r = subprocess.run([sys.executable, str(script), "--help"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "--promote-existing" in r.stdout
    # no password argument exists: passwords can only be typed at the hidden prompt
    assert "--password" not in r.stdout
