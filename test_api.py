from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.database as database
from app.main import app


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.delenv("ADMIN_USER", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", testing_session)
    database.Base.metadata.create_all(bind=engine)
    with TestClient(app) as test_client:
        yield test_client
    engine.dispose()


def test_create_shipments_group_company_and_keep_separate_history(client):
    first = client.post("/api/shipments", json={
        "date": "1/2/2569", "company": "บริษัท B.R.A. Trading จำกัด",
        "tracking": "EE 111 111 1", "cost": "45", "recipient": "Somchai",
    })
    second = client.post("/api/shipments", json={
        "date": "2/2/2569", "company": "BRA Trading",
        "tracking": "EE 222 222 2", "cost": "50", "recipient": "Somsri",
    })
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["date"] == "2026-02-01"
    assert first.json()["company_id"] == second.json()["company_id"]

    dashboard = client.get("/api/dashboard").json()
    companies = client.get("/api/companies").json()
    assert dashboard["total_shipments"] == 2
    assert dashboard["company_count"] == 1
    assert dashboard["total_cost"] == 95.0
    assert companies["items"][0]["count"] == 2
    assert len(client.get("/api/shipments").json()["items"]) == 2


def test_duplicate_tracking_is_warned_but_not_discarded(client):
    for name in ("Alpha", "Alpha"):
        response = client.post("/api/shipments", json={
            "date": "2026-02-01", "company": name,
            "tracking": "EE 123 456 789 TH", "cost": "12.50",
        })
        assert response.status_code == 200
    records = client.get("/api/shipments").json()["items"]
    assert len(records) == 2
    assert any("เคยบันทึกแล้ว" in warning for warning in records[0]["warnings"])


def test_csv_preview_and_confirm_api(client):
    payload = "วัน เดือน ปี,ชื่อบริษัท/ลูกค้า,เลขEMS,ค่าส่ง\n1/2/2569,Alpha Ltd.,EE 555 555 5,45\n".encode("utf-8-sig")
    preview = client.post("/api/import/preview", files={"file": ("shipments.csv", payload, "text/csv")})
    assert preview.status_code == 200
    assert preview.json()["total_rows"] == 1
    row = preview.json()["rows"][0]
    assert row["company"] == "Alpha Ltd."
    assert row["date"] == "2026-02-01"
    confirmed = client.post("/api/import/confirm", json={"records": preview.json()["rows"]})
    assert confirmed.status_code == 200
    assert confirmed.json()["saved"] == 1


def test_backup_restore_is_repeatable_and_preserves_unknown_rows(client):
    for location, raw in (("CSV แถว 2", "แถวข้อมูล A"), ("CSV แถว 3", "แถวข้อมูล B")):
        response = client.post("/api/shipments", json={
            "date": "", "company": "", "tracking": "", "note": raw,
            "raw_text": raw, "source_file": "unknown.csv", "source_location": location,
        })
        assert response.status_code == 200

    backup_response = client.get("/api/backup/export")
    backup = backup_response.json()
    first_restore = client.post("/api/backup/restore", json={"backup": backup, "replace": True})
    second_restore = client.post("/api/backup/restore", json={"backup": backup, "replace": False})
    assert first_restore.status_code == 200
    assert first_restore.json()["restored"] == 2
    assert second_restore.status_code == 200
    assert second_restore.json()["restored"] == 0
    assert client.get("/api/shipments").json()["total"] == 2
