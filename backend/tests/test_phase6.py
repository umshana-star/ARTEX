"""Phase 6: HTTP exchange capture, traffic API, encryption at rest, restart recovery."""
from __future__ import annotations

import datetime as dt
import sqlite3
import uuid

import pytest
from sqlalchemy import delete, select, update

from artex import security
from artex.config import Settings
from artex.db import SessionLocal, engine
from artex.models import (
    AppSetting,
    Evidence,
    Finding,
    HttpExchange,
    Job,
    Worker,
)
from artex.runtime import jobs as runtime
from artex.runtime.runners import clear_probe_backend, set_probe_backend
from artex.security import crypto

TARGET = "phase6.local.test"
SECRET_TOKEN = "sk-live-PHASE6SECRETVALUE"
SECRET_COOKIE = "SESSIONCOOKIE-PHASE6-SECRET"
SECRET_ENV = "DB_PASSWORD-PHASE6-SECRET"
LONG_BODY = ("phase6 response line with no secrets at all, repeated for the cap. " * 3000)

ZONE = {
    "hosts": {
        TARGET: {
            "addresses": ["127.0.0.1"],
            "ports": [443],
            "http": {
                "status": 200,
                "headers": {"Server": "phase6-synthetic", "Content-Type": "text/html",
                            "Set-Cookie": f"session={SECRET_COOKIE}"},
                "request_headers": {"Authorization": f"Bearer {SECRET_TOKEN}",
                                    "Cookie": f"session={SECRET_COOKIE}",
                                    "X-Api-Key": "api-key-phase6-secret",
                                    "Accept": "*/*"},
                "request_body": '{"api_key": "api-key-phase6-secret", "note": "hello"}',
                "response_body": f"<html><title>phase6</title>token {SECRET_TOKEN}</html>",
            },
            "paths": {
                "/.env": {"status": 200, "content_type": "text/plain",
                          "response_body": f"DB_PASSWORD={SECRET_ENV}"},
                "/openapi.json": {"status": 200, "content_type": "application/json",
                                  "response_body": '{"openapi": "3.0.0", "title": "phase6"}'},
            },
            "tls": {"protocol": "TLSv1.3", "cipher": "TLS_AES_256_GCM_SHA384",
                    "issuer": "Phase6 CA", "subject": TARGET,
                    "not_after": "2030-01-01"},
        }
    }
}


@pytest.fixture(autouse=True)
def _queue_and_backend():
    from artex.engines.discovery import SyntheticProbeBackend

    runtime.AUTO_DISPATCH = False
    set_probe_backend(lambda: SyntheticProbeBackend(ZONE))
    s = SessionLocal()
    try:
        s.execute(delete(AppSetting))
        # Other test files can leave a job mid-flight; a stale `running` row would
        # take the only queue slot and hide this file's work.
        s.execute(update(Job).where(Job.state.in_(("queued", "running")))
                  .values(state="cancelled"))
        s.commit()
    finally:
        s.close()
    yield
    runtime.AUTO_DISPATCH = True
    clear_probe_backend()
    s = SessionLocal()
    try:
        s.execute(delete(AppSetting))
        s.commit()
    finally:
        s.close()


def _assessment(client, *, authorized: bool = True) -> str:
    r = client.post("/assessments", json={
        "name": f"p6-{uuid.uuid4().hex[:6]}",
        "targets": [{"kind": "domain", "value": TARGET}]})
    assert r.status_code == 201, r.text
    aid = r.json()["id"]
    if authorized:
        assert client.post(f"/assessments/{aid}/authorize",
                           json={"intensity": "safe"}).status_code == 200
    return aid


def _run_discovery(client, aid: str) -> str:
    r = client.post("/api/jobs", json={"type": "discovery", "assessment_id": aid})
    assert r.status_code == 201, r.text
    job_id = r.json()["id"]
    s = SessionLocal()
    try:
        runtime.claim_jobs(s)
    finally:
        s.close()
    runtime.execute_job(job_id)
    return job_id


def _raw_db() -> sqlite3.Connection:
    path = engine.url.database
    return sqlite3.connect(path)


# ---- capture ---------------------------------------------------------------

def test_every_http_request_writes_an_exchange(operator_client):
    aid = _assessment(operator_client)
    job_id = _run_discovery(operator_client, aid)

    s = SessionLocal()
    try:
        rows = s.execute(select(HttpExchange).where(
            HttpExchange.assessment_id == aid)).scalars().all()
        assert rows, "a discovery run must write exchange rows"
        assert all(r.run_id == job_id for r in rows)
        assert all(r.discovery_job_id for r in rows)
        assert all(r.target == TARGET and r.host == TARGET for r in rows)
        assert all(r.method == "GET" for r in rows)
        assert all(r.duration_ms >= 0 for r in rows)
        assert all(r.response_status == 200 for r in rows)
        assert any(r.finding_id for r in rows), "an exchange links to its finding"
        urls = {r.url for r in rows}
        assert f"https://{TARGET}" in urls
        assert f"https://{TARGET}/.env" in urls
        first = next(r for r in rows if r.url == f"https://{TARGET}")
        assert "phase6" in (first.response_body or "")
        assert first.created_at is not None
    finally:
        s.close()

    body = operator_client.get(f"/api/traffic?run={job_id}").json()
    assert body["total"] == len(rows)
    assert body["items"][0]["run_id"] == job_id


def test_no_secret_reaches_the_database_or_the_api(operator_client):
    aid = _assessment(operator_client)
    _run_discovery(operator_client, aid)

    raw = _raw_db()
    try:
        blobs = [r[0] or "" for r in raw.execute(
            "SELECT request_body FROM http_exchanges")]
        blobs += [r[0] or "" for r in raw.execute(
            "SELECT response_body FROM http_exchanges")]
        blobs += [r[0] or "" for r in raw.execute("SELECT request_headers FROM http_exchanges")]
        blobs += [r[0] or "" for r in raw.execute("SELECT data FROM evidence")]
        headers_raw = " ".join(r[0] or "" for r in raw.execute(
            "SELECT response_headers FROM http_exchanges"))
    finally:
        raw.close()
    joined = "\n".join(blobs) + headers_raw
    for secret in (SECRET_TOKEN, SECRET_COOKIE, SECRET_ENV,
                   "api-key-phase6-secret"):
        assert secret not in joined, f"{secret} leaked into stored data"

    listing = operator_client.get("/api/traffic")
    assert SECRET_TOKEN not in listing.text
    exchange = next(i for i in listing.json()["items"]
                    if i["url"] == f"https://{TARGET}")
    detail = operator_client.get(f"/api/traffic/{exchange['id']}")
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["request"]["headers"]["Authorization"].startswith("***")
    assert body["response"]["headers"]["set-cookie"].startswith("***")
    for secret in (SECRET_TOKEN, SECRET_COOKIE, SECRET_ENV):
        assert secret not in detail.text


def test_bodies_and_evidence_are_ciphertext_on_disk(operator_client):
    aid = _assessment(operator_client)
    _run_discovery(operator_client, aid)

    raw = _raw_db()
    try:
        body = raw.execute(
            "SELECT response_body FROM http_exchanges WHERE url = ?",
            (f"https://{TARGET}",)).fetchone()[0]
        env_row = raw.execute("SELECT data FROM evidence LIMIT 1").fetchone()[0]
    finally:
        raw.close()
    assert body.startswith("v1:"), body[:40]
    assert "phase6" not in body and "<html>" not in body
    assert env_row.startswith("v1:"), env_row[:40]

    listing = operator_client.get("/api/traffic").json()
    item = next(i for i in listing["items"] if i["url"] == f"https://{TARGET}")
    detail = operator_client.get(f"/api/traffic/{item['id']}").json()
    assert detail["encrypted"] is True and detail["redacted"] is True
    assert "phase6" in detail["response"]["body"]
    assert "api_key" in detail["request"]["body"]


def test_a_wrong_key_fails_cleanly(operator_client, monkeypatch):
    aid = _assessment(operator_client)
    _run_discovery(operator_client, aid)
    items = operator_client.get("/api/traffic").json()["items"]
    exchange_id = next(i for i in items if i["url"] == f"https://{TARGET}")["id"]

    monkeypatch.setattr(crypto, "load_key", lambda: b"\x01" * 32)
    r = operator_client.get(f"/api/traffic/{exchange_id}")
    assert r.status_code == 409, r.text
    assert "evidence key" in r.json()["detail"]
    assert "phase6" not in r.text


def test_caps_record_the_original_size(operator_client):
    from artex.engines.discovery import SyntheticProbeBackend

    zone = {"hosts": {TARGET: {
        "addresses": ["127.0.0.1"], "ports": [443],
        "http": {"status": 200, "headers": {"Server": "phase6-synthetic"},
                 "response_body": LONG_BODY},
    }}}
    set_probe_backend(lambda: SyntheticProbeBackend(zone))
    aid = _assessment(operator_client)
    _run_discovery(operator_client, aid)

    s = SessionLocal()
    try:
        row = s.execute(select(HttpExchange).where(
            HttpExchange.assessment_id == aid,
            HttpExchange.url == f"https://{TARGET}")).scalars().one()
        assert bool(row.response_body_capped) is True
        assert row.response_body_size == len(LONG_BODY.encode())
        body = operator_client.get(f"/api/traffic/{row.id}").json()
        assert body["response"]["body_capped"] is True
        assert body["response"]["body_size"] == len(LONG_BODY.encode())
        assert len(body["response"]["body"]) <= 64 * 1024
    finally:
        s.close()


# ---- traffic API -----------------------------------------------------------

def test_filters_sort_and_pagination(operator_client):
    aid = _assessment(operator_client)
    job_id = _run_discovery(operator_client, aid)
    scope = f"assessment_id={aid}"
    base = operator_client.get(f"/api/traffic?{scope}").json()
    total = base["total"]
    assert total >= 3

    def count(query: str) -> int:
        return operator_client.get(f"/api/traffic?{scope}&{query}").json()["total"]

    assert count(f"target={TARGET}") == total
    assert count("target=nope.test") == 0
    assert count(f"run={job_id}") == total
    assert count(f"host={TARGET}") == total
    assert count("method=POST") == 0
    assert count("method=GET") == total
    assert count("status_class=2xx") == total
    assert count("status_class=5") == 0
    assert count("q=.env") >= 1
    assert count("q=missing-string") == 0

    window = operator_client.get(
        f"/api/traffic?{scope}&page_size=1&page=2").json()
    assert window["total"] == total and len(window["items"]) == 1
    assert window["showing"] == 1

    today = dt.datetime.now(dt.timezone.utc).date()
    tomorrow = today + dt.timedelta(days=1)
    assert count(f"from={today.isoformat()}&to={tomorrow.isoformat()}") == total
    assert count("to=2000-01-01") == 0

    slowest = operator_client.get(
        f"/api/traffic?{scope}&sort=-duration").json()["items"]
    assert slowest[0]["duration_ms"] >= slowest[-1]["duration_ms"]
    assert operator_client.get("/api/traffic?sort=bogus").status_code == 422


def test_summary_per_target(operator_client):
    aid = _assessment(operator_client)
    _run_discovery(operator_client, aid)
    summary = operator_client.get(f"/api/traffic/summary?assessment_id={aid}").json()
    assert summary["targets"] == 1
    row = summary["items"][0]
    assert row["target"] == TARGET
    assert row["exchanges"] == summary["total_exchanges"] >= 1
    assert row["status_2xx"] >= 1 and row["status_5xx"] == 0
    assert row["hosts"] == [TARGET]
    assert row["avg_duration_ms"] >= 0 and row["last_seen"]


def test_traffic_reads_for_both_roles(operator_client, reviewer_client, client):
    aid = _assessment(operator_client)
    _run_discovery(operator_client, aid)
    assert client.get("/api/traffic").status_code == 401
    assert client.get("/api/traffic/summary").status_code == 401
    assert reviewer_client.get("/api/traffic").status_code == 200
    exchange_id = reviewer_client.get("/api/traffic").json()["items"][0]["id"]
    assert reviewer_client.get(f"/api/traffic/{exchange_id}").status_code == 200
    assert operator_client.get("/api/traffic/" + "0" * 32).status_code == 404


# ---- encryption and rotation ----------------------------------------------

def test_production_without_a_key_is_a_startup_error():
    with pytest.raises(security.crypto.EvidenceKeyError):
        crypto.check_startup_key(Settings(env="prod", evidence_key=None))
    crypto.check_startup_key(Settings(env="prod", evidence_key="11" * 32))
    with pytest.raises(security.crypto.EvidenceKeyError):
        crypto.check_startup_key(Settings(env="prod", evidence_key="not-a-key"))


def test_encrypt_round_trip_and_wrong_key():
    key = b"\x02" * 32
    other = b"\x03" * 32
    blob = crypto.encrypt_text("hello evidence", key=key)
    assert blob.startswith("v1:") and "hello" not in blob
    assert crypto.decrypt_text(blob, key=key) == "hello evidence"
    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt_text(blob, key=other)


def test_key_rotation_reencrypts_rows(operator_client, monkeypatch):
    old = crypto.load_key()
    new = b"\x05" * 32
    aid = _assessment(operator_client)
    _run_discovery(operator_client, aid)

    s = SessionLocal()
    try:
        counts = crypto.rotate_keys(s, old, new)
        assert counts["reencrypted"] >= 2
        assert counts["unreadable"] == 0
    finally:
        s.close()
    raw = _raw_db()
    try:
        body = raw.execute(
            "SELECT response_body FROM http_exchanges WHERE url = ?",
            (f"https://{TARGET}",)).fetchone()[0]
        blob = raw.execute("SELECT data FROM evidence LIMIT 1").fetchone()[0]
    finally:
        raw.close()
    assert crypto.decrypt_text(blob, key=new).startswith("{")
    assert "phase6" in crypto.decrypt_text(body, key=new)
    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt_text(body, key=old)

    # Put every row back on the real key, so later tests read them again.
    s = SessionLocal()
    try:
        back = crypto.rotate_keys(s, new, old)
        assert back["unreadable"] == 0
    finally:
        s.close()


# ---- restart recovery ------------------------------------------------------

def test_restart_marks_running_jobs_failed_and_requeue_works(operator_client):
    aid = _assessment(operator_client)
    # A restart test needs a clean queue: no earlier test may leave work behind.
    s = SessionLocal()
    try:
        s.execute(update(Job).where(Job.state == "queued").values(state="cancelled"))
        s.commit()
    finally:
        s.close()
    running = operator_client.post("/api/jobs", json={
        "type": "discovery", "assessment_id": aid}).json()
    queued = operator_client.post("/api/jobs", json={
        "type": "discovery", "assessment_id": aid}).json()

    s = SessionLocal()
    try:
        runtime.claim_jobs(s, limit=1)
    finally:
        s.close()
    s = SessionLocal()
    try:
        interrupted = runtime.recover_interrupted(s)
        assert running["id"] in interrupted
    finally:
        s.close()

    body = operator_client.get(f"/api/jobs/{running['id']}").json()
    assert body["state"] == "failed"
    assert "runner restarted" in body["error"]
    assert "re-queue" in body["error"]
    assert operator_client.get(f"/api/jobs/{queued['id']}").json()["state"] == "queued"

    r = operator_client.post(f"/api/jobs/{running['id']}/requeue")
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "queued" and r.json()["error"] is None

    s = SessionLocal()
    try:
        claimed = runtime.claim_jobs(s)
        assert running["id"] in claimed
    finally:
        s.close()
    runtime.execute_job(running["id"])
    assert operator_client.get(f"/api/jobs/{running['id']}").json()["state"] == "completed"

    assert operator_client.post(f"/api/jobs/{running['id']}/requeue").status_code == 409


def test_restart_resets_busy_workers():
    s = SessionLocal()
    try:
        s.add(Worker(name=f"busy-{uuid.uuid4().hex[:6]}", state="busy",
                     current_job_id="x" * 32))
        s.commit()
        runtime.recover_interrupted(s)
        workers = s.execute(select(Worker)).scalars().all()
        assert all(w.state != "busy" and w.current_job_id is None for w in workers)
    finally:
        s.close()


def test_exchange_rows_bound_to_a_finding(operator_client):
    aid = _assessment(operator_client)
    _run_discovery(operator_client, aid)
    s = SessionLocal()
    try:
        row = s.execute(select(HttpExchange).where(
            HttpExchange.assessment_id == aid,
            HttpExchange.finding_id.isnot(None))).scalars().first()
        assert row is not None
        finding = s.get(Finding, row.finding_id)
        assert finding is not None and finding.evidence
        assert isinstance(s.execute(select(Evidence)).scalars().first().data, dict)
        assert s.get(Job, row.run_id) is not None
    finally:
        s.close()
