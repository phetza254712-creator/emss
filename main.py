from __future__ import annotations

import base64
from contextlib import asynccontextmanager
import csv
import hmac
import hashlib
import io
import json
import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from .database import AuditLog, Company, SessionLocal, Shipment, get_db, init_db
from .drive_backup import DriveNotConfigured, backup_to_drive, download_drive_backup, drive_status, list_drive_backups
from .importers import import_file
from .parsing import FIELDS, normalize_company_name, normalize_tracking, parse_date, tracking_warnings

load_dotenv()

APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"
MAX_UPLOAD_BYTES = 30 * 1024 * 1024

@asynccontextmanager
async def lifespan(_app: FastAPI):
    if os.getenv("APP_ENV", "").lower() == "production":
        if not os.getenv("ADMIN_USER", "").strip() or not os.getenv("ADMIN_PASSWORD", ""):
            raise RuntimeError("Production requires both ADMIN_USER and ADMIN_PASSWORD")
    init_db()
    yield


app = FastAPI(title="EMS Management Pro API", version="2.0.0", description="ระบบจัดการประวัติการส่ง EMS แยกตามบริษัท", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "").split(",") if os.getenv("CORS_ORIGINS") else [],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def optional_basic_auth(request: Request, call_next):
    username = os.getenv("ADMIN_USER", "").strip()
    password = os.getenv("ADMIN_PASSWORD", "")
    if username or password:
        if request.url.path == "/api/health":
            return await call_next(request)
        auth = request.headers.get("authorization", "")
        valid = False
        if auth.startswith("Basic "):
            try:
                decoded = base64.b64decode(auth[6:], validate=True).decode("utf-8")
                supplied_user, supplied_password = decoded.split(":", 1)
                valid = hmac.compare_digest(supplied_user, username) and hmac.compare_digest(supplied_password, password)
            except Exception:
                valid = False
        if not valid:
            from fastapi.responses import Response
            return Response("Authentication required", status_code=401, headers={"WWW-Authenticate": 'Basic realm="EMS Management Pro"'})
    return await call_next(request)


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "service": "EMS Management Pro", "version": "2.0.0"}


@app.get("/", response_class=HTMLResponse)
def home():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/manifest.webmanifest")
def web_manifest():
    return FileResponse(STATIC_DIR / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/sw.js")
def service_worker():
    return FileResponse(STATIC_DIR / "sw.js", media_type="application/javascript", headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/icons", StaticFiles(directory=APP_DIR.parent / "icons"), name="icons")


class ShipmentInput(BaseModel):
    date: str = ""
    company: str = ""
    tracking: str = ""
    recipient: str = ""
    recipient_phone: str = ""
    sender_phone: str = ""
    sender_address: str = ""
    recipient_address: str = ""
    cost: str | float | int | None = None
    service: str = ""
    status: str = "ส่งแล้ว"
    reference: str = ""
    note: str = ""
    raw_text: str = ""
    source_file: str = ""
    source_location: str = ""
    warnings: list[str] = Field(default_factory=list)
    confidence: str = "manual"


class ImportConfirm(BaseModel):
    records: list[dict[str, Any]]


class RestoreInput(BaseModel):
    backup: dict[str, Any]
    replace: bool = False


class MergeInput(BaseModel):
    target_company_id: int


def _audit(db: Session, action: str, entity_type: str = "", entity_id: str = "", details: dict | None = None) -> None:
    db.add(AuditLog(action=action, entity_type=entity_type, entity_id=str(entity_id), details=details or {}))


def _company_for(db: Session, name: str) -> Company | None:
    normalized = normalize_company_name(name)
    if not normalized:
        return None
    company = db.scalar(select(Company).where(Company.normalized_name == normalized))
    if company is None:
        company = Company(name=name.strip(), normalized_name=normalized)
        db.add(company)
        db.flush()
    elif len(name.strip()) > len(company.name):
        # Prefer a fuller display label while preserving the group ID.
        company.name = name.strip()
    return company


def _to_decimal(value: Any) -> Decimal | None:
    if value is None or str(value).strip() == "":
        return None
    cleaned = str(value).replace(",", "").replace("฿", "").replace("บาท", "").replace("THB", "").strip()
    try:
        result = Decimal(cleaned)
    except InvalidOperation as exc:
        raise HTTPException(status_code=422, detail="ค่าส่งต้องเป็นตัวเลข") from exc
    if not result.is_finite() or result < 0 or result > Decimal("9999999999.99"):
        raise HTTPException(status_code=422, detail="ค่าส่งต้องอยู่ระหว่าง 0 ถึง 9,999,999,999.99 บาท")
    return result.quantize(Decimal("0.01"))


def _serialize(shipment: Shipment) -> dict[str, Any]:
    return {
        "id": shipment.id,
        "backup_key": shipment.backup_key,
        "company_id": shipment.company_id,
        "date": shipment.date,
        "company": shipment.company_name_snapshot or (shipment.company.name if shipment.company else ""),
        "tracking": shipment.tracking,
        "recipient": shipment.recipient,
        "recipient_phone": shipment.recipient_phone,
        "sender_phone": shipment.sender_phone,
        "sender_address": shipment.sender_address,
        "recipient_address": shipment.recipient_address,
        "cost": float(shipment.cost) if shipment.cost is not None else None,
        "service": shipment.service,
        "status": shipment.status,
        "reference": shipment.reference,
        "note": shipment.note,
        "raw_text": shipment.raw_text,
        "source_file": shipment.source_file,
        "source_location": shipment.source_location,
        "warnings": shipment.warnings or [],
        "confidence": shipment.confidence,
        "created_at": shipment.created_at.isoformat() if shipment.created_at else None,
        "updated_at": shipment.updated_at.isoformat() if shipment.updated_at else None,
    }


def _save_shipment(db: Session, data: dict[str, Any], current: Shipment | None = None) -> Shipment:
    date_value = str(data.get("date") or "").strip()
    date_warning = []
    if date_value:
        normalized_date = parse_date(date_value)
        if normalized_date:
            date_value = normalized_date
        else:
            # Preserve the source value rather than silently dropping a row.
            date_warning.append(f"วันที่ส่งอ่านไม่สำเร็จ: {date_value} — โปรดตรวจสอบ")
            date_value = date_value[:50]
    company_name = str(data.get("company") or "").strip()[:255]
    company = _company_for(db, company_name) if company_name else None
    tracking = str(data.get("tracking") or "").strip()[:100]
    tracking_key = normalize_tracking(tracking)
    warnings = [str(w)[:500] for w in (data.get("warnings") or []) if str(w).strip()]
    warnings.extend(date_warning)
    warnings.extend(tracking_warnings(tracking))
    duplicate = None
    if tracking_key:
        query = select(Shipment).where(Shipment.tracking_normalized == tracking_key)
        if current is not None:
            query = query.where(Shipment.id != current.id)
        duplicate = db.scalar(query.limit(1))
    if duplicate:
        warnings.append(f"เลข EMS นี้เคยบันทึกแล้วในรายการ #{duplicate.id} — โปรดตรวจสอบว่าเป็นการส่งซ้ำหรือไม่")
    warnings = list(dict.fromkeys(warnings))

    if current is None:
        current = Shipment()
        db.add(current)
    if data.get("backup_key"):
        current.backup_key = str(data.get("backup_key"))[:64]
    current.company_id = company.id if company else None
    current.company_name_snapshot = company_name
    current.date = date_value
    current.tracking = tracking
    current.tracking_normalized = tracking_key
    current.recipient = str(data.get("recipient") or "")[:255]
    current.recipient_phone = str(data.get("recipient_phone") or "")[:60]
    current.sender_phone = str(data.get("sender_phone") or "")[:60]
    current.sender_address = str(data.get("sender_address") or "")[:4000]
    current.recipient_address = str(data.get("recipient_address") or "")[:4000]
    current.cost = _to_decimal(data.get("cost"))
    current.service = str(data.get("service") or "")[:100]
    current.status = str(data.get("status") or "ส่งแล้ว")[:100]
    current.reference = str(data.get("reference") or "")[:150]
    current.note = str(data.get("note") or "")[:4000]
    current.raw_text = str(data.get("raw_text") or "")[:20000]
    current.source_file = str(data.get("source_file") or "")[:255]
    current.source_location = str(data.get("source_location") or "")[:255]
    current.warnings = warnings
    current.confidence = str(data.get("confidence") or "manual")[:20]
    db.flush()
    return current


def _all_shipments(db: Session) -> list[Shipment]:
    return list(db.scalars(select(Shipment).options(joinedload(Shipment.company)).order_by(Shipment.date.desc(), Shipment.id.desc())).unique())


def _summary(db: Session) -> dict[str, Any]:
    records = _all_shipments(db)
    today = datetime.now(timezone(timedelta(hours=7))).date()
    monday = today - timedelta(days=today.weekday())
    month_prefix = today.strftime("%Y-%m")
    year_prefix = today.strftime("%Y")
    company_groups: dict[str, dict[str, Any]] = {}
    for item in records:
        if not item.company_id:
            continue
        group = company_groups.setdefault(str(item.company_id), {"id": item.company_id, "name": item.company_name_snapshot or item.company.name, "count": 0, "total_cost": 0.0, "trackings": []})
        group["count"] += 1
        group["total_cost"] += float(item.cost or 0)
        if item.tracking:
            group["trackings"].append(item.tracking)
    companies = sorted(company_groups.values(), key=lambda x: (-x["count"], x["name"].casefold()))
    cost = lambda rows: round(sum(float(r.cost or 0) for r in rows), 2)
    by_date = [r for r in records if r.date]
    return {
        "total_shipments": len(records),
        "company_count": len(companies),
        "today_count": sum(1 for r in records if r.date == today.isoformat()),
        "week_count": sum(1 for r in records if r.date and monday.isoformat() <= r.date <= today.isoformat()),
        "month_count": sum(1 for r in records if r.date.startswith(month_prefix)),
        "year_count": sum(1 for r in records if r.date.startswith(year_prefix)),
        "month_cost": cost([r for r in records if r.date.startswith(month_prefix)]),
        "total_cost": cost(records),
        "warning_count": sum(1 for r in records if r.warnings),
        "missing_tracking": sum(1 for r in records if not r.tracking),
        "companies": companies[:12],
        "recent": [_serialize(r) for r in records[:10]],
    }


def _backup_payload(db: Session) -> dict[str, Any]:
    records = [_serialize(r) for r in _all_shipments(db)]
    companies = [{"id": c.id, "name": c.name, "normalized_name": c.normalized_name} for c in db.scalars(select(Company).order_by(Company.id))]
    return {"schema": "ems-management-pro-backup", "version": 1, "exported_at": datetime.now(timezone.utc).isoformat(), "companies": companies, "shipments": records}


@app.get("/api/dashboard")
def dashboard(db: Session = Depends(get_db)):
    return _summary(db)


@app.get("/api/shipments")
def get_shipments(
    q: str = "", company_id: int | None = None, date_from: str = "", date_to: str = "",
    warnings_only: bool = False, page: int = 1, page_size: int = 100, db: Session = Depends(get_db)
):
    query = select(Shipment).options(joinedload(Shipment.company))
    if company_id:
        query = query.where(Shipment.company_id == company_id)
    if date_from:
        query = query.where(Shipment.date >= date_from)
    if date_to:
        query = query.where(Shipment.date <= date_to)
    if q.strip():
        term = f"%{q.strip()}%"
        query = query.where(or_(Shipment.company_name_snapshot.ilike(term), Shipment.tracking.ilike(term), Shipment.recipient.ilike(term), Shipment.recipient_phone.ilike(term), Shipment.reference.ilike(term), Shipment.note.ilike(term)))
    rows = list(db.scalars(query.order_by(Shipment.date.desc(), Shipment.id.desc())).unique())
    if warnings_only:
        rows = [r for r in rows if r.warnings]
    total = len(rows)
    page = max(1, page)
    page_size = min(max(1, page_size), 500)
    selected = rows[(page - 1) * page_size: page * page_size]
    return {"items": [_serialize(r) for r in selected], "total": total, "page": page, "page_size": page_size, "pages": (total + page_size - 1) // page_size}


@app.post("/api/shipments")
def create_shipment(payload: ShipmentInput, db: Session = Depends(get_db)):
    record = _save_shipment(db, payload.model_dump())
    _audit(db, "shipment.create", "shipment", record.id, {"tracking": record.tracking})
    db.commit()
    db.refresh(record)
    return _serialize(record)


@app.put("/api/shipments/{shipment_id}")
def update_shipment(shipment_id: int, payload: ShipmentInput, db: Session = Depends(get_db)):
    record = db.get(Shipment, shipment_id)
    if not record:
        raise HTTPException(status_code=404, detail="ไม่พบรายการ EMS")
    _save_shipment(db, payload.model_dump(), current=record)
    _audit(db, "shipment.update", "shipment", record.id, {"tracking": record.tracking})
    db.commit()
    db.refresh(record)
    return _serialize(record)


@app.get("/api/shipments/{shipment_id}")
def get_shipment(shipment_id: int, db: Session = Depends(get_db)):
    record = db.scalar(select(Shipment).options(joinedload(Shipment.company)).where(Shipment.id == shipment_id))
    if not record:
        raise HTTPException(status_code=404, detail="ไม่พบรายการ EMS")
    return _serialize(record)


@app.delete("/api/shipments/{shipment_id}")
def delete_shipment(shipment_id: int, db: Session = Depends(get_db)):
    record = db.get(Shipment, shipment_id)
    if not record:
        raise HTTPException(status_code=404, detail="ไม่พบรายการ EMS")
    _audit(db, "shipment.delete", "shipment", record.id, {"tracking": record.tracking})
    db.delete(record)
    db.commit()
    return {"ok": True}


@app.get("/api/companies")
def get_companies(q: str = "", db: Session = Depends(get_db)):
    groups: dict[int, dict[str, Any]] = {}
    for shipment in _all_shipments(db):
        if not shipment.company_id:
            continue
        group = groups.setdefault(shipment.company_id, {"id": shipment.company_id, "name": shipment.company_name_snapshot or (shipment.company.name if shipment.company else ""), "count": 0, "total_cost": 0.0, "last_sent": "", "trackings": []})
        group["count"] += 1
        group["total_cost"] += float(shipment.cost or 0)
        group["last_sent"] = max(group["last_sent"], shipment.date or "")
        if shipment.tracking:
            group["trackings"].append(shipment.tracking)
    result = sorted(groups.values(), key=lambda g: (-g["count"], g["name"].casefold()))
    if q.strip():
        result = [g for g in result if q.casefold() in g["name"].casefold()]
    for g in result:
        g["total_cost"] = round(g["total_cost"], 2)
    return {"items": result, "total": len(result)}


@app.post("/api/companies/{company_id}/merge")
def merge_company(company_id: int, payload: MergeInput, db: Session = Depends(get_db)):
    source = db.get(Company, company_id)
    target = db.get(Company, payload.target_company_id)
    if not source or not target:
        raise HTTPException(status_code=404, detail="ไม่พบบริษัทที่ต้องการรวม")
    if source.id == target.id:
        raise HTTPException(status_code=400, detail="ไม่สามารถรวมบริษัทเข้ากับตัวเองได้")
    for shipment in db.scalars(select(Shipment).where(Shipment.company_id == source.id)):
        shipment.company_id = target.id
        shipment.company_name_snapshot = target.name
    db.delete(source)
    _audit(db, "company.merge", "company", target.id, {"merged_company_id": company_id})
    db.commit()
    return {"ok": True, "target_company": target.name}


@app.post("/api/import/preview")
async def import_preview(file: UploadFile = File(...)):
    filename = Path(file.filename or "upload").name
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="ไฟล์ใหญ่เกิน 30 MB")
    try:
        result = import_file(filename, content)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"อ่านไฟล์ไม่สำเร็จ: {exc}") from exc
    return result


@app.post("/api/import/confirm")
def import_confirm(payload: ImportConfirm, db: Session = Depends(get_db)):
    if not payload.records:
        raise HTTPException(status_code=400, detail="ไม่มีรายการสำหรับบันทึก")
    if len(payload.records) > 5000:
        raise HTTPException(status_code=413, detail="ไฟล์มีรายการเกิน 5,000 แถวต่อครั้ง")
    records = []
    try:
        for raw in payload.records:
            records.append(_save_shipment(db, raw))
        db.flush()
        _audit(db, "shipment.import", "shipment", "batch", {"count": len(records)})
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"ok": True, "saved": len(records), "items": [_serialize(r) for r in records[:20]]}


@app.get("/api/backup/export")
def backup_export(db: Session = Depends(get_db)):
    payload = _backup_payload(db)
    raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    filename = f"EMS-Management-Pro-{datetime.now(timezone(timedelta(hours=7))).date().isoformat()}.json"
    return StreamingResponse(io.BytesIO(raw), media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.post("/api/backup/restore")
def backup_restore(payload: RestoreInput, db: Session = Depends(get_db)):
    backup = payload.backup
    if backup.get("schema") != "ems-management-pro-backup" or not isinstance(backup.get("shipments"), list):
        raise HTTPException(status_code=422, detail="รูปแบบไฟล์สำรองไม่ถูกต้อง")
    shipments = backup["shipments"]
    if len(shipments) > 100000:
        raise HTTPException(status_code=413, detail="ไฟล์สำรองมีจำนวนรายการมากเกินไป")
    try:
        if payload.replace:
            db.query(Shipment).delete(synchronize_session=False)
            db.query(Company).delete(synchronize_session=False)
        def backup_signature(item: dict[str, Any]) -> tuple[str, str]:
            stable_key = str(item.get("backup_key") or "").strip()
            if stable_key:
                return ("backup_key", stable_key)
            tracking_key = normalize_tracking(item.get("tracking"))
            company_key = normalize_company_name(item.get("company"))
            date_key = str(item.get("date") or "")
            recipient_key = str(item.get("recipient") or "")
            source_id = str(item.get("id") or "")
            if tracking_key:
                raw_key = "|".join((source_id, date_key, tracking_key, company_key, recipient_key))
                return ("tracking", hashlib.sha256(raw_key.encode("utf-8")).hexdigest())
            # Rows without a tracking number must remain individually restorable.
            raw_key = "|".join((source_id, date_key, company_key, recipient_key, str(item.get("source_file") or ""), str(item.get("source_location") or ""), str(item.get("raw_text") or item.get("note") or "")))
            return ("raw", hashlib.sha256(raw_key.encode("utf-8")).hexdigest())

        existing = set()
        if not payload.replace:
            for item in db.scalars(select(Shipment)):
                existing.add(backup_signature({
                    "backup_key": item.backup_key, "date": item.date, "tracking": item.tracking, "company": item.company_name_snapshot,
                    "recipient": item.recipient, "source_file": item.source_file,
                    "source_location": item.source_location, "raw_text": item.raw_text, "note": item.note,
                }))
        restored = 0
        for item in shipments:
            key = backup_signature(item)
            if key in existing:
                continue
            _save_shipment(db, item)
            existing.add(key)
            restored += 1
        _audit(db, "backup.restore", "backup", "restore", {"restored": restored, "replace": payload.replace})
        db.commit()
        return {"ok": True, "restored": restored, "received": len(shipments)}
    except Exception:
        db.rollback()
        raise


@app.get("/api/drive/status")
def get_drive_status():
    return drive_status()


@app.post("/api/drive/backup")
def drive_backup(db: Session = Depends(get_db)):
    try:
        result = backup_to_drive(_backup_payload(db))
        _audit(db, "backup.drive", "backup", "drive", {"files": result.get("files", [])})
        db.commit()
        return {"ok": True, **result}
    except DriveNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"สำรอง Google Drive ไม่สำเร็จ: {exc}") from exc


@app.get("/api/drive/backups")
def get_drive_backups():
    try:
        return {"items": list_drive_backups()}
    except DriveNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"อ่านรายการ Google Drive ไม่สำเร็จ: {exc}") from exc


@app.post("/api/drive/restore/{file_id}")
def restore_drive_backup(file_id: str, replace: bool = False, db: Session = Depends(get_db)):
    try:
        payload = download_drive_backup(file_id)
    except DriveNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"ดาวน์โหลดไฟล์สำรองจาก Drive ไม่สำเร็จ: {exc}") from exc
    return backup_restore(RestoreInput(backup=payload, replace=replace), db)


@app.get("/api/export/xlsx")
def export_xlsx(q: str = "", company_id: int | None = None, date_from: str = "", date_to: str = "", db: Session = Depends(get_db)):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    query = select(Shipment).options(joinedload(Shipment.company))
    if company_id:
        query = query.where(Shipment.company_id == company_id)
    if date_from:
        query = query.where(Shipment.date >= date_from)
    if date_to:
        query = query.where(Shipment.date <= date_to)
    if q.strip():
        term = f"%{q.strip()}%"
        query = query.where(or_(Shipment.company_name_snapshot.ilike(term), Shipment.tracking.ilike(term), Shipment.recipient.ilike(term), Shipment.note.ilike(term)))
    records = list(db.scalars(query.order_by(Shipment.date.desc(), Shipment.id.desc())).unique())
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "ประวัติ EMS"
    headers = ["วันที่ส่ง", "บริษัท/ลูกค้า", "เลข EMS", "ชื่อผู้รับ", "เบอร์โทรผู้รับ", "เบอร์โทรผู้ส่ง", "ที่อยู่ผู้ส่ง", "ที่อยู่ผู้รับ", "ค่าส่ง (บาท)", "ประเภทบริการ", "สถานะ", "เลขอ้างอิง", "หมายเหตุ", "แหล่งที่มา", "ตำแหน่งต้นฉบับ", "คำเตือน"]
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="17384E")
        cell.alignment = Alignment(horizontal="center")
    for r in records:
        values = [r.date, r.company_name_snapshot, r.tracking, r.recipient, r.recipient_phone, r.sender_phone, r.sender_address, r.recipient_address, float(r.cost) if r.cost is not None else None, r.service, r.status, r.reference, r.note, r.source_file, r.source_location, " | ".join(r.warnings or [])]
        sheet.append([("'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v) for v in values])
    widths = [14, 28, 24, 24, 18, 18, 32, 32, 15, 18, 16, 18, 30, 24, 24, 44]
    for index, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)
    name = f"EMS-Management-Pro-{datetime.now(timezone(timedelta(hours=7))).date().isoformat()}.xlsx"
    return StreamingResponse(output, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/audit")
def get_audit(limit: int = 100, db: Session = Depends(get_db)):
    limit = min(max(limit, 1), 500)
    items = list(db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)))
    return {"items": [{"id": x.id, "action": x.action, "entity_type": x.entity_type, "entity_id": x.entity_id, "details": x.details, "created_at": x.created_at.isoformat()} for x in items]}
