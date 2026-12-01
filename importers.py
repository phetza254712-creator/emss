from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from .parsing import parse_csv_bytes, parse_matrix, parse_text

ALLOWED_EXTENSIONS = {"xlsx", "xls", "xlsm", "csv", "docx", "pdf", "txt", "tsv", "png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff"}


def _parse_spreadsheet(data: bytes, filename: str) -> dict[str, Any]:
    ext = Path(filename).suffix.lower()
    if ext == ".csv":
        return parse_csv_bytes(data, filename)

    import openpyxl
    workbook = None
    errors: list[str] = []
    if ext == ".xls":
        try:
            import xlrd
            book = xlrd.open_workbook(file_contents=data)
            sheets: list[dict[str, Any]] = []
            output_rows: list[dict[str, Any]] = []
            unclassified: list[dict[str, Any]] = []
            for sheet in book.sheets():
                matrix = [[sheet.cell_value(r, c) for c in range(sheet.ncols)] for r in range(sheet.nrows)]
                parsed = parse_matrix(matrix, source_file=filename, sheet_name=sheet.name)
                output_rows.extend(parsed["rows"])
                unclassified.extend(parsed["unclassified"])
                sheets.append({"name": sheet.name, "rows": parsed["total_non_empty_rows"]})
            return {"rows": output_rows, "unclassified": unclassified, "sheets": sheets, "errors": errors}
        except ImportError as exc:
            raise ValueError("อ่านไฟล์ .xls ต้องติดตั้ง xlrd") from exc

    try:
        workbook = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise ValueError(f"เปิดไฟล์ Excel ไม่สำเร็จ: {exc}") from exc
    all_rows: list[dict[str, Any]] = []
    all_unclassified: list[dict[str, Any]] = []
    sheet_summaries: list[dict[str, Any]] = []
    try:
        for sheet in workbook.worksheets:
            matrix = [list(row) for row in sheet.iter_rows(values_only=True)]
            parsed = parse_matrix(matrix, source_file=filename, sheet_name=sheet.title)
            all_rows.extend(parsed["rows"])
            all_unclassified.extend(parsed["unclassified"])
            sheet_summaries.append({"name": sheet.title, "rows": parsed["total_non_empty_rows"]})
    finally:
        workbook.close()
    return {"rows": all_rows, "unclassified": all_unclassified, "sheets": sheet_summaries, "errors": errors}


def _parse_docx(data: bytes, filename: str) -> dict[str, Any]:
    from docx import Document
    try:
        document = Document(io.BytesIO(data))
    except Exception as exc:
        raise ValueError(f"เปิดไฟล์ Word ไม่สำเร็จ: {exc}") from exc
    all_rows: list[dict[str, Any]] = []
    unclassified: list[dict[str, Any]] = []
    sheets: list[dict[str, Any]] = []
    for index, table in enumerate(document.tables, start=1):
        matrix = [[cell.text.strip() for cell in row.cells] for row in table.rows]
        parsed = parse_matrix(matrix, source_file=filename, sheet_name=f"ตาราง {index}")
        all_rows.extend(parsed["rows"])
        unclassified.extend(parsed["unclassified"])
        sheets.append({"name": f"ตาราง {index}", "rows": parsed["total_non_empty_rows"]})
    text_lines = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
    if not all_rows and text_lines:
        text_records = parse_text("\n".join(text_lines), source_file=filename, page_label="Word")
        all_rows.extend(text_records)
        sheets.append({"name": "ข้อความ Word", "rows": len(text_lines)})
    return {"rows": all_rows, "unclassified": unclassified, "sheets": sheets, "errors": []}


def _ocr_image(image: Any) -> tuple[str, float | None]:
    try:
        import pytesseract
        from PIL import Image, ImageOps, ImageEnhance
        if not isinstance(image, Image.Image):
            image = Image.open(image)
        image = ImageOps.exif_transpose(image).convert("L")
        image = ImageEnhance.Contrast(image).enhance(1.7)
        data = pytesseract.image_to_data(image, lang="tha+eng", output_type=pytesseract.Output.DICT, config="--psm 6")
        words = [word for word in data["text"] if word.strip()]
        confidences = [float(value) for value, word in zip(data["conf"], data["text"]) if word.strip() and str(value).replace(".", "", 1).isdigit() and float(value) >= 0]
        # Keep line boundaries approximately by grouping block/paragraph/line identifiers.
        groups: dict[tuple[str, str, str], list[str]] = {}
        for i, word in enumerate(data["text"]):
            if not word.strip():
                continue
            key = (str(data["block_num"][i]), str(data["par_num"][i]), str(data["line_num"][i]))
            groups.setdefault(key, []).append(word)
        text = "\n".join(" ".join(parts) for parts in groups.values())
        confidence = sum(confidences) / len(confidences) if confidences else None
        return text, confidence
    except ImportError as exc:
        raise ValueError("ระบบ OCR ต้องติดตั้ง Pillow และ pytesseract") from exc
    except Exception as exc:
        message = str(exc)
        if "tesseract is not installed" in message.lower() or "not found" in message.lower():
            raise ValueError("ไม่พบโปรแกรม Tesseract OCR ในเครื่องเซิร์ฟเวอร์ ต้องติดตั้ง Tesseract พร้อมภาษาไทยและอังกฤษ") from exc
        raise ValueError(f"OCR อ่านภาพไม่สำเร็จ: {exc}") from exc


def _parse_pdf(data: bytes, filename: str) -> dict[str, Any]:
    from pypdf import PdfReader
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:
        raise ValueError(f"เปิดไฟล์ PDF ไม่สำเร็จ: {exc}") from exc
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    ocr_pages: list[int] = []
    for page_no, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        if len(text.strip()) < 20:
            try:
                import fitz
                import pytesseract
                from PIL import Image
                pdf = fitz.open(stream=data, filetype="pdf")
                page_image = pdf[page_no - 1].get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                image = Image.open(io.BytesIO(page_image.tobytes("png")))
                text, _ = _ocr_image(image)
                ocr_pages.append(page_no)
                pdf.close()
            except Exception as exc:
                errors.append(f"หน้า {page_no}: ไม่สามารถ OCR ได้ ({exc})")
        if text.strip():
            rows.extend(parse_text(text, source_file=filename, page_label=f"PDF หน้า {page_no}"))
        else:
            rows.append({"date": "", "company": "", "tracking": "", "recipient": "", "recipient_phone": "", "sender_phone": "", "sender_address": "", "recipient_address": "", "cost": "", "service": "", "status": "", "reference": "", "note": "", "raw_text": "", "source_file": filename, "source_location": f"PDF หน้า {page_no}", "warnings": ["หน้านี้ไม่มีข้อความอ่านได้ ต้องตรวจสอบต้นฉบับ"], "confidence": "low"})
    return {"rows": rows, "unclassified": [], "sheets": [{"name": f"หน้า {i}", "rows": 1} for i in range(1, len(reader.pages) + 1)], "errors": errors, "ocr_pages": ocr_pages}


def import_file(filename: str, data: bytes) -> dict[str, Any]:
    if not data:
        raise ValueError("ไฟล์ว่าง")
    extension = Path(filename).suffix.lower().lstrip(".")
    if extension not in ALLOWED_EXTENSIONS:
        raise ValueError("ไฟล์ชนิดนี้ยังไม่รองรับ รองรับ Excel, CSV, Word, PDF, TXT และรูปภาพ")
    if len(data) > 30 * 1024 * 1024:
        raise ValueError("ไฟล์ใหญ่เกิน 30 MB")
    if extension in {"xlsx", "xls", "xlsm", "csv"}:
        result = _parse_spreadsheet(data, filename)
    elif extension == "docx":
        result = _parse_docx(data, filename)
    elif extension == "pdf":
        result = _parse_pdf(data, filename)
    elif extension in {"txt", "tsv"}:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp874", errors="replace")
        if extension == "tsv" or "\t" in text:
            import csv
            matrix = list(csv.reader(io.StringIO(text), delimiter="\t"))
            parsed = parse_matrix(matrix, source_file=filename, sheet_name="ข้อความ")
            result = {**parsed, "sheets": [{"name": "ข้อความ", "rows": parsed["total_non_empty_rows"]}], "errors": []}
        else:
            result = {"rows": parse_text(text, source_file=filename), "unclassified": [], "sheets": [], "errors": []}
    else:
        from PIL import Image
        image = Image.open(io.BytesIO(data))
        text, confidence = _ocr_image(image)
        result = {"rows": parse_text(text, source_file=filename, page_label="OCR ภาพ"), "unclassified": [], "sheets": [{"name": "OCR ภาพ", "rows": len(text.splitlines())}], "errors": [], "ocr_confidence": confidence, "extracted_text": text}
    result["file_name"] = filename
    result["total_rows"] = len(result.get("rows", [])) + len(result.get("unclassified", []))
    return result
