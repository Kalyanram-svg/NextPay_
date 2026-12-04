"""Enhancement 5 - expanded audit logging, filtering, visibility and secret exclusion."""
from datetime import datetime, timezone

from sqlalchemy import text

from app.database import SessionLocal, engine
from app.models import AuditLog
from app.services.audit_service import log_activity
from tests.conftest import SAMPLE, register_and_login
from tests.helpers import make_prediction
from tests.test_bulk_prediction import make_csv, upload
from tests.test_rbac import admin  # noqa: F401  (fixture)


def types_of(client, headers, **params):
    return [l["activity_type"] for l in client.get("/api/audit-logs", headers=headers, params={"page_size": 100, **params}).json()["items"]]


def test_events_have_entity_type_and_status(client, auth):
    register_and_login(client, "alice@example.com")
    make_prediction(client, auth, "EV-1")
    client.post("/api/auth/login", json={"email": "alice@example.com", "password": "wrong"})
    items = client.get("/api/audit-logs", headers=auth, params={"page_size": 100}).json()["items"]
    pred = next(i for i in items if i["activity_type"] == "PREDICTION_CREATED")
    assert pred["entity_type"] == "prediction" and pred["status"] == "SUCCESS" and pred["reference_id"] == "EV-1"
    failed = next(i for i in items if i["activity_type"] == "LOGIN_FAILED")
    assert failed["status"] == "FAILURE" and failed["actor"] == "Workspace"  # masked in public feed
    assert client.get("/api/audit-logs", headers=auth, params={"status": "FAILURE"}).json()["total"] == 1
    assert client.get("/api/audit-logs", headers=auth, params={"entity_type": "prediction"}).json()["total"] == 1
    assert client.get("/api/audit-logs", headers=auth, params={"status": "MAYBE"}).status_code == 422


def test_full_event_coverage(client, auth, admin):  # noqa: F811
    a, b = make_prediction(client, auth, "A"), make_prediction(client, auth, "B")
    client.get("/api/predictions/compare", headers=auth, params={"ids": f"{a['id']},{b['id']}"})
    bu = upload(client, auth, make_csv([{**SAMPLE, "SEX": 9}, SAMPLE])).json()
    client.get(f"/api/bulk-uploads/{bu['id']}/error-report.csv", headers=auth)
    client.get(f"/api/reports/customer/{a['id']}", headers=auth)
    client.put("/api/settings/risk-bands", headers=admin, json={"low_max": 0.2, "medium_max": 0.7})
    client.delete(f"/api/predictions/{b['id']}", headers=auth)
    got = set(types_of(client, auth))
    assert {"LOGIN", "PREDICTION_CREATED", "CUSTOMER_COMPARED", "BULK_UPLOAD_STARTED", "BULK_UPLOAD",
            "REPORT_DOWNLOADED", "REPORT_GENERATED", "SETTINGS_UPDATED", "RECORD_DELETED"} <= got


def test_date_filter_uses_local_days(client, auth):
    register_and_login(client, "alice@example.com")
    with SessionLocal() as db:
        uid = db.execute(text("SELECT id FROM users WHERE email='alice@example.com'")).scalar()
        log_activity(db, uid, "SETTINGS_UPDATED", None, {"x": 1})
    with engine.begin() as c:  # 00:30 IST on 18 Nov == 19:00 UTC on 17 Nov
        ts = datetime(2026, 11, 17, 19, 0, tzinfo=timezone.utc)
        if engine.dialect.name == "mysql":
            ts = ts.replace(tzinfo=None)
        c.execute(text("UPDATE audit_logs SET created_at=:t WHERE activity_type='SETTINGS_UPDATED'"), {"t": ts})
    day = {"start": "2026-11-18", "end": "2026-11-18", "activity_type": "SETTINGS_UPDATED"}
    assert client.get("/api/audit-logs", headers=auth, params=day).json()["total"] == 1
    assert client.get("/api/audit-logs", headers=auth, params={**day, "tz": "UTC"}).json()["total"] == 0


def test_public_audit_logs_mask_user_emails(client, auth):
    make_prediction(client, auth, "PUBLIC-EVENT")
    with SessionLocal() as db:
        log_activity(db, None, "MODEL_INTEGRITY_VERIFIED")
    items = client.get("/api/audit-logs", headers=auth, params={"page_size": 100}).json()["items"]
    assert all(i["actor"] in ("Workspace", "System") for i in items)
    assert "public-workspace@nextpay.local" not in str(items)


def test_admin_sees_system_wide_and_system_events(client, auth, admin):  # noqa: F811
    user_hdr = register_and_login(client, "alice@example.com")
    make_prediction(client, auth, "ALICE-1")
    with SessionLocal() as db:
        log_activity(db, None, "MODEL_INTEGRITY_VERIFIED", None, {"status": "VERIFIED"})
    all_logs = client.get("/api/admin/audit-logs", headers=admin, params={"page_size": 100}).json()["items"]
    actors = {i["actor"] for i in all_logs}
    assert {"alice@example.com", "System"} <= actors
    system = client.get("/api/admin/audit-logs", headers=admin, params={"system_only": True}).json()["items"]
    assert system and all(i["actor"] == "System" and i["user_id"] is None for i in system)
    uid = client.get("/api/auth/me", headers=user_hdr).json()["id"]
    alice = client.get("/api/admin/audit-logs", headers=admin, params={"user_id": uid}).json()["items"]
    assert alice and all(i["user_id"] == uid for i in alice)
    assert client.get("/api/admin/audit-logs", headers=admin, params={"search": "alice@"}).json()["total"] >= 1


def test_secrets_never_reach_audit_metadata(client, auth):
    user_hdr = register_and_login(client, "alice@example.com")
    with SessionLocal() as db:
        log_activity(db, None, "SETTINGS_UPDATED", None,
                     {"password": "p", "nested": {"access_token": "t", "ok": 1}, "JWT_SECRET_KEY": "s", "Database_URL": "u", "kept": "yes"})
        stored = db.query(AuditLog).filter(AuditLog.activity_type == "SETTINGS_UPDATED").all()[-1].meta
    assert stored == {"nested": {"ok": 1}, "kept": "yes"}
    client.post("/api/auth/change-password", headers=user_hdr, json={"current_password": "Password123", "new_password": "NewPassword123"})
    with SessionLocal() as db:
        dump = str([(a.meta, a.reference_id) for a in db.query(AuditLog).all()])
    for secret in ("Password123", "NewPassword123", "$argon2", "Bearer", "test-secret-key"):
        assert secret not in dump
