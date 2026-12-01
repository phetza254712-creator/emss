from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any


class DriveNotConfigured(RuntimeError):
    pass


def _drive_service():
    raw_credentials = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    folder_id = os.getenv("GOOGLE_DRIVE_FOLDER_ID", "").strip()
    if not raw_credentials or not folder_id:
        raise DriveNotConfigured("ยังไม่ได้ตั้งค่า GOOGLE_SERVICE_ACCOUNT_JSON และ GOOGLE_DRIVE_FOLDER_ID")
    try:
        from google.oauth2 import service_account
        from googleapiclient.discovery import build
        info = json.loads(raw_credentials)
        credentials = service_account.Credentials.from_service_account_info(
            info, scopes=["https://www.googleapis.com/auth/drive"]
        )
        return build("drive", "v3", credentials=credentials, cache_discovery=False), folder_id
    except Exception as exc:
        raise DriveNotConfigured(f"ตั้งค่า Google Drive ไม่ถูกต้อง: {exc}") from exc


def drive_status() -> dict[str, Any]:
    configured = bool(os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip() and os.getenv("GOOGLE_DRIVE_FOLDER_ID", "").strip())
    return {"configured": configured, "provider": "Google Drive", "mode": "Service Account", "message": "พร้อมสำรอง" if configured else "ต้องตั้งค่า Service Account และ Folder ID ใน Environment Variables"}


def _find_file(service, folder_id: str, name: str):
    escaped_name = name.replace("'", "\\'")
    query = f"'{folder_id}' in parents and name = '{escaped_name}' and trashed = false"
    response = service.files().list(q=query, pageSize=20, orderBy="modifiedTime desc", fields="files(id,name,modifiedTime,size)").execute()
    files = response.get("files", [])
    return files[0] if files else None


def backup_to_drive(payload: dict[str, Any]) -> dict[str, Any]:
    from googleapiclient.http import MediaInMemoryUpload
    service, folder_id = _drive_service()
    date_stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    files_written = []
    for filename in (f"EMS-Management-Pro-Backup-{date_stamp}.json", "EMS-Management-Pro-Latest-Backup.json"):
        body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        media = MediaInMemoryUpload(body, mimetype="application/json", resumable=False)
        existing = _find_file(service, folder_id, filename)
        if existing:
            result = service.files().update(fileId=existing["id"], media_body=media, fields="id,name,modifiedTime").execute()
            operation = "updated"
        else:
            metadata = {"name": filename, "mimeType": "application/json", "parents": [folder_id], "appProperties": {"emsManagementPro": "true"}}
            result = service.files().create(body=metadata, media_body=media, fields="id,name,modifiedTime").execute()
            operation = "created"
        files_written.append({"id": result.get("id"), "name": result.get("name"), "modified_time": result.get("modifiedTime"), "operation": operation})
    return {"files": files_written, "record_count": len(payload.get("shipments", []))}


def list_drive_backups() -> list[dict[str, Any]]:
    service, folder_id = _drive_service()
    query = f"'{folder_id}' in parents and trashed = false and name contains 'EMS-Management-Pro'"
    response = service.files().list(q=query, pageSize=100, orderBy="modifiedTime desc", fields="files(id,name,modifiedTime,size)").execute()
    return response.get("files", [])


def download_drive_backup(file_id: str) -> dict[str, Any]:
    from googleapiclient.http import MediaIoBaseDownload
    import io
    service, _ = _drive_service()
    request = service.files().get_media(fileId=file_id)
    buffer = io.BytesIO()
    downloader = MediaIoBaseDownload(buffer, request)
    done = False
    while not done:
        _, done = downloader.next_chunk()
    payload = json.loads(buffer.getvalue().decode("utf-8"))
    if payload.get("schema") != "ems-management-pro-backup" or not isinstance(payload.get("shipments"), list):
        raise ValueError("ไฟล์ใน Drive ไม่ใช่ข้อมูลสำรอง EMS Management Pro")
    return payload
