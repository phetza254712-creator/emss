from __future__ import annotations

import csv
import io
import re
import unicodedata
from datetime import date, datetime, timedelta
from typing import Any, Iterable

FIELDS = (
    "date", "company", "tracking", "recipient", "recipient_phone",
    "sender_phone", "sender_address", "recipient_address", "cost",
    "service", "status", "reference", "note",
)

HEADER_ALIASES: dict[str, set[str]] = {
    "date": {"วันที่ส่ง", "วันที่", "วันส่ง", "วันเดือนปี", "วัน เดือน ปี", "วันที่จัดส่ง", "วันที่รับฝาก", "วันรับฝาก", "date", "shipdate", "shippingdate"},
    "company": {"บริษัท", "ชื่อบริษัท", "บริษัท/ลูกค้า", "ชื่อบริษัท/ลูกค้า", "ลูกค้า", "ชื่อลูกค้า", "ผู้ส่ง", "ชื่อผู้ส่ง", "ต้นทาง", "company", "companyname", "customer", "customername", "sender", "client"},
    "tracking": {"เลขems", "เลข ems", "เลขอีเอ็มเอส", "หมายเลขems", "เลขพัสดุ", "เลขติดตาม", "หมายเลขพัสดุ", "เลขที่พัสดุ", "เลขที่ems", "รหัสพัสดุ", "tracking", "trackingnumber", "trackno", "ems", "barcode", "consignmentno"},
    "recipient": {"ผู้รับ", "ชื่อผู้รับ", "ผู้รับพัสดุ", "ชื่อผู้รับพัสดุ", "recipient", "recipientname", "consignee"},
    "recipient_phone": {"เบอร์โทรผู้รับ", "โทรศัพท์ผู้รับ", "เบอร์ผู้รับ", "โทรผู้รับ", "recipientphone", "recipienttel", "consigneephone"},
    "sender_phone": {"เบอร์โทรผู้ส่ง", "โทรศัพท์ผู้ส่ง", "เบอร์ผู้ส่ง", "โทรผู้ส่ง", "senderphone", "sendertel", "companyphone"},
    "recipient_address": {"ที่อยู่ผู้รับ", "ที่อยู่ปลายทาง", "ที่อยู่จัดส่ง", "ที่อยู่ผู้รับพัสดุ", "recipientaddress", "deliveryaddress", "destinationaddress"},
    "sender_address": {"ที่อยู่บริษัท", "ที่อยู่ผู้ส่ง", "ที่อยู่ต้นทาง", "ที่อยู่ลูกค้า", "companyaddress", "senderaddress", "originaddress"},
    "cost": {"ค่าส่ง", "ค่าจัดส่ง", "ราคา", "ค่าบริการ", "ค่าขนส่ง", "จำนวนเงิน", "ยอดเงิน", "ค่าธรรมเนียม", "cost", "price", "shippingcost", "amount", "fee", "charge"},
    "service": {"บริการ", "ประเภทบริการ", "ประเภทพัสดุ", "service", "servicetype"},
    "status": {"สถานะ", "status"},
    "reference": {"เลขอ้างอิง", "เลขที่ใบส่ง", "เลขที่รายการ", "reference", "referenceno", "invoice"},
    "note": {"หมายเหตุ", "รายละเอียด", "บันทึก", "note", "remark", "description", "memo"},
}


def clean(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, date):
        return value.isoformat()
    return re.sub(r"[\r\n\t\u00a0]+", " ", str(value)).strip()


def compact(value: Any) -> str:
    text = unicodedata.normalize("NFKC", clean(value)).casefold()
    return re.sub(r"[\s_\-./\\()[\]{}（）:：;,'\"`~!@#$%^&*+=<>?|]+", "", text)


_ALIAS_LOOKUP = {compact(alias): field for field, aliases in HEADER_ALIASES.items() for alias in aliases}


def field_for_header(value: Any) -> str | None:
    key = compact(value)
    if not key:
        return None
    if key in _ALIAS_LOOKUP:
        return _ALIAS_LOOKUP[key]
    patterns = (
        ("tracking", r"(?:เลขems|เลขอีเอ็มเอส|เลขพัสดุ|เลขติดตาม|tracking|barcode)"),
        ("date", r"(?:วันที่ส่ง|วันเดือนปี|วันที่จัดส่ง|shipdate)"),
        ("company", r"(?:ชื่อบริษัท|ชื่อลูกค้า|บริษัทลูกค้า|companyname|customername)"),
        ("recipient", r"(?:ชื่อผู้รับ|recipientname|consignee)"),
        ("cost", r"(?:ค่าส่ง|ค่าจัดส่ง|ค่าขนส่ง|shippingcost)"),
    )
    for field, pattern in patterns:
        if re.search(pattern, key, re.I):
            return field
    return None


def parse_date(value: Any) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        # Excel serial dates (Excel's 1900 date system).
        if 20000 <= value <= 90000:
            d = datetime(1899, 12, 30) + timedelta(days=int(round(value)))
            return d.date().isoformat()
        return ""
    text = clean(value)
    if not text:
        return ""
    match = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if match:
        year, month, day = map(int, match.groups())
        if year > 2400:
            year -= 543
        return _valid_date(year, month, day)
    match = re.fullmatch(r"(\d{1,2})[\s./-](\d{1,2})[\s./-](\d{2,4})", text)
    if match:
        day, month, year = map(int, match.groups())
        if year < 100:
            year += 2500 if year >= 50 else 2000
        if year > 2400:
            year -= 543
        return _valid_date(year, month, day)
    # ISO-like dates only; avoid locale-dependent guesses for ambiguous strings.
    return ""


def _valid_date(year: int, month: int, day: int) -> str:
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return ""


def normalize_tracking(value: Any) -> str:
    return re.sub(r"[^A-Z0-9]", "", clean(value).upper().replace("–", "-").replace("—", "-"))


def find_trackings(value: Any) -> list[str]:
    text = clean(value).upper()
    patterns = [
        r"(?<![A-Z0-9])[A-Z]{2}[\s-]*(?:\d[\s-]*){6,13}(?:[A-Z]{2})?(?![A-Z0-9])",
        # Numeric-only tracking identifiers are accepted only at 12-15 digits
        # to avoid treating Thai mobile phone numbers as EMS codes.
        r"(?<!\d)\d{12,15}(?!\d)",
    ]
    results: list[str] = []
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            normalized = normalize_tracking(match.group(0))
            if len(normalized) >= 8 and normalized not in results:
                results.append(normalized)
    return results


def tracking_warnings(value: Any) -> list[str]:
    normalized = normalize_tracking(value)
    if not normalized:
        return []
    if re.fullmatch(r"[A-Z]{2}\d{6,13}[A-Z]{0,2}", normalized) or re.fullmatch(r"\d{12,15}", normalized):
        return []
    return ["รูปแบบเลขติดตามไม่ตรงรูปแบบทั่วไป โปรดตรวจสอบ (ระบบยังเก็บข้อมูลไว้)"]


def normalize_company_name(value: Any) -> str:
    # Remove legal suffixes before Unicode normalization: NFKC can decompose Thai sara am.
    text = clean(value).casefold()
    text = re.sub(r"บริษัท|บจก\.?|หจก\.?|ห้างหุ้นส่วนจำกัด|ห้างหุ้นส่วน|จำกัดมหาชน|จำกัด|มหาชน", " ", text)
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"\b(?:co\.?\s*ltd\.?|company|limited|ltd\.?|incorporated|inc\.?|corp\.?|corporation)\b", " ", text, flags=re.I)
    return re.sub(r"[^\w\u0E00-\u0E7F]", "", text, flags=re.UNICODE)


def _is_cost(value: Any) -> bool:
    text = clean(value).replace(",", "").replace("฿", "").replace("บาท", "").strip()
    return bool(re.fullmatch(r"\d+(?:\.\d{1,2})?", text))


def _is_address(value: Any) -> bool:
    text = clean(value)
    return len(text) >= 14 and bool(re.search(r"ถนน|ซอย|ตำบล|อำเภอ|จังหวัด|แขวง|เขต|หมู่|road|street|district|province", text, re.I))


def _looks_company(value: Any) -> bool:
    return bool(re.search(r"บริษัท|จำกัด|มหาชน|หจก\.?|ห้างหุ้นส่วน|co\.?\s*ltd|company|limited|trading|logistic|logistics|express|transport|ขนส่ง", clean(value), re.I))


def _row_text(row: Iterable[Any]) -> str:
    return " | ".join(clean(v) for v in row if clean(v))


def _find_header(matrix: list[list[Any]]) -> tuple[int, dict[int, str]]:
    best_index, best_map = -1, {}
    for index, row in enumerate(matrix[:60]):
        mapped: dict[int, str] = {}
        used: set[str] = set()
        for col, value in enumerate(row):
            field = field_for_header(value)
            if field and field not in used:
                mapped[col] = field
                used.add(field)
        if len(mapped) > len(best_map):
            best_index, best_map = index, mapped
    return best_index, best_map


def _infer_columns(matrix: list[list[Any]], header_index: int) -> dict[int, str]:
    sample = matrix[header_index + 1: header_index + 41]
    width = max((len(row) for row in sample), default=0)
    metrics: list[dict[str, float]] = []
    for col in range(width):
        values = [row[col] for row in sample if col < len(row) and clean(row[col])]
        if not values:
            metrics.append({})
            continue
        rate = lambda predicate: sum(1 for value in values if predicate(value)) / len(values)
        text_rate = rate(lambda v: bool(re.search(r"[A-Za-z\u0E00-\u0E7F]", clean(v))) and not parse_date(v) and not find_trackings(v) and not _is_address(v))
        metrics.append({
            "tracking": rate(lambda v: bool(find_trackings(v))),
            "date": rate(lambda v: bool(parse_date(v))),
            "cost": rate(_is_cost),
            "address": rate(_is_address),
            "company": rate(_looks_company),
            "text": text_rate,
        })
    chosen: dict[int, str] = {}
    used_cols: set[int] = set()

    def assign(field: str, score_key: str, threshold: float, alt_key: str | None = None) -> None:
        candidates: list[tuple[float, int]] = []
        for col, metric in enumerate(metrics):
            if col in used_cols:
                continue
            score = metric.get(score_key, 0.0)
            if alt_key:
                score = max(score, metric.get(alt_key, 0.0) * 0.75)
            candidates.append((score, col))
        if candidates:
            score, col = max(candidates)
            if score > threshold:
                chosen[col] = field
                used_cols.add(col)

    assign("tracking", "tracking", 0.20)
    assign("date", "date", 0.25)
    assign("cost", "cost", 0.65)
    assign("sender_address", "address", 0.40)
    assign("company", "company", 0.50, "text")
    assign("recipient", "text", 0.68)
    return chosen


def parse_matrix(matrix: list[list[Any]], source_file: str = "", sheet_name: str = "") -> dict[str, Any]:
    rows = [list(row) for row in matrix]
    header_index, header_map = _find_header(rows)
    has_header = bool(header_map)
    start = header_index + 1 if has_header else 0
    inferred = _infer_columns(rows, header_index if has_header else -1)
    fields = dict(inferred)
    fields.update(header_map)

    # Preserve explicit header mappings and avoid duplicate inferred assignments.
    seen: set[str] = set()
    for col, field in list(fields.items()):
        if col in header_map:
            continue
        if field in seen or field in header_map.values():
            fields.pop(col, None)
        else:
            seen.add(field)

    parsed: list[dict[str, Any]] = []
    unclassified: list[dict[str, str]] = []
    company_context = ""
    for index in range(start, len(rows)):
        row = rows[index]
        raw_text = _row_text(row)
        if not raw_text:
            continue
        record: dict[str, Any] = {field: "" for field in FIELDS}
        record.update({"raw_text": raw_text, "source_file": source_file, "source_location": f"{sheet_name or 'ข้อมูล'} แถว {index + 1}", "warnings": [], "confidence": "low"})
        for col, field in fields.items():
            if col >= len(row) or not clean(row[col]):
                continue
            value = row[col]
            if field == "date":
                record[field] = parse_date(value) or clean(value)
                if record[field] and not parse_date(value):
                    record["warnings"].append("อ่านวันที่ไม่สำเร็จ โปรดตรวจสอบ")
            elif field == "cost":
                raw_cost = clean(value).replace(",", "").replace("฿", "").replace("บาท", "").strip()
                match = re.search(r"\d+(?:\.\d{1,2})?", raw_cost)
                record[field] = match.group(0) if match else ""
                if raw_cost and not match:
                    record["warnings"].append("อ่านค่าส่งไม่เป็นตัวเลข โปรดตรวจสอบ")
            else:
                record[field] = clean(value)
        if not record["company"] and company_context:
            record["company"] = company_context
        if record["company"]:
            company_context = record["company"]

        if not record["tracking"]:
            candidates = find_trackings(raw_text)
            if len(candidates) == 1:
                record["tracking"] = candidates[0]
            elif len(candidates) > 1:
                record["warnings"].append("พบเลขติดตามหลายเลขในแถวเดียว โปรดตรวจสอบการจับคู่")
        if record["tracking"]:
            record["warnings"].extend(tracking_warnings(record["tracking"]))
        populated = any(clean(record.get(field)) for field in FIELDS)
        if populated:
            filled = sum(bool(clean(record.get(field))) for field in FIELDS)
            record["confidence"] = "high" if filled >= 3 and record["tracking"] else "medium" if filled >= 2 else "low"
            parsed.append(record)
        else:
            unclassified.append({"raw_text": raw_text, "source_location": record["source_location"], "reason": "ยังจำแนกคอลัมน์ไม่ได้"})

    return {
        "rows": parsed,
        "unclassified": unclassified,
        "header_row": header_index if has_header else -1,
        "inferred_columns": [{"column": col, "field": field} for col, field in sorted(fields.items())],
        "total_non_empty_rows": len(parsed) + len(unclassified),
    }


_TEXT_LABELS: dict[str, re.Pattern[str]] = {
    "date": re.compile(r"(?:วันที่ส่ง|วันที่จัดส่ง|วันที่รับฝาก|วันเดือนปี|วันที่|date)\s*[:：=\-]?\s*(\d{1,4}[./-]\d{1,2}[./-]\d{1,4})", re.I),
    "company": re.compile(r"(?:ชื่อบริษัท\s*/\s*ลูกค้า|บริษัท\s*/\s*ลูกค้า|ชื่อบริษัท|บริษัท|ชื่อลูกค้า|ลูกค้า|ผู้ส่ง|sender|company|customer)\s*[:：=\-]?\s*(.+)$", re.I),
    "tracking": re.compile(r"(?:เลข\s*EMS|เลขพัสดุ|เลขติดตาม|tracking(?:\s*number)?)\s*[:：=\-]?\s*([A-Z]{2}[\s-]*[A-Z0-9\s-]{6,18})", re.I),
    "recipient": re.compile(r"(?:ชื่อผู้รับ|ผู้รับพัสดุ|ผู้รับ|recipient|consignee)\s*[:：=\-]?\s*(.+)$", re.I),
    "recipient_phone": re.compile(r"(?:เบอร์โทรผู้รับ|โทรศัพท์ผู้รับ|เบอร์ผู้รับ|โทรผู้รับ|recipientphone)\s*[:：=\-]?\s*([+()\d\-\s]{8,})", re.I),
    "sender_phone": re.compile(r"(?:เบอร์โทรผู้ส่ง|โทรศัพท์ผู้ส่ง|เบอร์ผู้ส่ง|โทรผู้ส่ง|senderphone)\s*[:：=\-]?\s*([+()\d\-\s]{8,})", re.I),
    "recipient_address": re.compile(r"(?:ที่อยู่ผู้รับ|ที่อยู่ปลายทาง|ที่อยู่จัดส่ง)\s*[:：=\-]?\s*(.+)$", re.I),
    "sender_address": re.compile(r"(?:ที่อยู่ผู้ส่ง|ที่อยู่บริษัท|ที่อยู่ต้นทาง)\s*[:：=\-]?\s*(.+)$", re.I),
    "cost": re.compile(r"(?:ค่าส่ง|ค่าจัดส่ง|ค่าบริการ|ค่าขนส่ง|ราคา|จำนวนเงิน|ยอดเงิน|amount|fee|price)\s*[:：=\-]?\s*(?:฿\s*)?(\d[\d,]*(?:\.\d{1,2})?)", re.I),
    "service": re.compile(r"(?:ประเภทบริการ|บริการ|service)\s*[:：=\-]?\s*(.+)$", re.I),
    "status": re.compile(r"(?:สถานะ|status)\s*[:：=\-]?\s*(.+)$", re.I),
    "reference": re.compile(r"(?:เลขอ้างอิง|เลขที่รายการ|เลขที่ใบส่ง|reference)\s*[:：=\-]?\s*(.+)$", re.I),
}


def parse_text(text: str, source_file: str = "", page_label: str = "ข้อความ") -> list[dict[str, Any]]:
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    if not lines:
        return []
    full_text = "\n".join(lines)

    def labeled(field: str, scope: list[str]) -> str:
        pattern = _TEXT_LABELS[field]
        for line in scope:
            match = pattern.search(line)
            if match and match.group(1).strip():
                return match.group(1).strip()
        return ""

    # Read explicit tracking labels first. Fall back to EMS-like identifiers only.
    positions: list[tuple[str, int]] = []
    for index, line in enumerate(lines):
        labeled_tracking = labeled("tracking", [line])
        candidates = find_trackings(labeled_tracking or line)
        for tracking in candidates:
            if (tracking, index) not in positions:
                positions.append((tracking, index))

    global_date = labeled("date", lines)
    global_company = labeled("company", lines)
    if not global_company:
        global_company = next((line for line in lines if _looks_company(line) and not find_trackings(line)), "")
    global_date = parse_date(global_date) or global_date or next((parse_date(line) for line in lines if parse_date(line)), "")

    def strip_company_label(value: str) -> str:
        return re.sub(r"^(?:ชื่อบริษัท|บริษัท|ลูกค้า|ผู้ส่ง|sender|company|customer)\s*[:：=\-]?\s*", "", value, flags=re.I).strip()

    if not positions:
        record = {field: "" for field in FIELDS}
        record.update({
            "date": parse_date(global_date) or global_date,
            "company": strip_company_label(global_company),
            "recipient": labeled("recipient", lines),
            "recipient_phone": labeled("recipient_phone", lines),
            "sender_phone": labeled("sender_phone", lines),
            "recipient_address": labeled("recipient_address", lines),
            "sender_address": labeled("sender_address", lines),
            "cost": labeled("cost", lines).replace(",", ""),
            "service": labeled("service", lines),
            "status": labeled("status", lines),
            "reference": labeled("reference", lines),
            "note": full_text[:1200], "raw_text": full_text, "source_file": source_file,
            "source_location": page_label, "warnings": ["อ่านพบข้อความแต่ยังตรวจจับเลข EMS ไม่ได้ โปรดตรวจสอบ"], "confidence": "low",
        })
        return [record]

    records: list[dict[str, Any]] = []
    for tracking, index in positions:
        context = lines[max(0, index - 5): min(len(lines), index + 6)]
        def pick(field: str) -> str:
            return labeled(field, context) or (global_date if field == "date" else global_company if field == "company" else "")
        company = strip_company_label(pick("company"))
        date_value = pick("date")
        cost_value = labeled("cost", context).replace(",", "")
        record = {field: "" for field in FIELDS}
        record.update({
            "date": parse_date(date_value) or date_value,
            "company": company,
            "tracking": tracking,
            "recipient": labeled("recipient", context),
            "recipient_phone": labeled("recipient_phone", context),
            "sender_phone": labeled("sender_phone", context),
            "recipient_address": labeled("recipient_address", context),
            "sender_address": labeled("sender_address", context),
            "cost": cost_value,
            "service": labeled("service", context),
            "status": labeled("status", context),
            "reference": labeled("reference", context),
            "note": " | ".join(line for line in context if line != lines[index] and line != global_company)[:500],
            "raw_text": "\n".join(context), "source_file": source_file,
            "source_location": f"{page_label} บรรทัด {index + 1}", "warnings": [],
            "confidence": "medium" if company and date_value else "low",
        })
        if not company:
            record["warnings"].append("ยังระบุบริษัทไม่ได้ โปรดตรวจสอบ")
        if not date_value:
            record["warnings"].append("ยังระบุวันที่ส่งไม่ได้ โปรดตรวจสอบ")
        record["warnings"].extend(tracking_warnings(tracking))
        records.append(record)
    return records


def parse_csv_bytes(data: bytes, filename: str = "") -> dict[str, Any]:
    decoded = None
    for encoding in ("utf-8-sig", "cp874", "tis-620", "latin-1"):
        try:
            decoded = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if decoded is None:
        raise ValueError("ไม่สามารถถอดรหัสไฟล์ CSV ได้")
    sample = decoded[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    matrix = list(csv.reader(io.StringIO(decoded), dialect))
    result = parse_matrix(matrix, source_file=filename, sheet_name="CSV")
    result["sheets"] = [{"name": "CSV", "rows": result["total_non_empty_rows"]}]
    result["errors"] = []
    return result
