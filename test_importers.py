from __future__ import annotations

from io import BytesIO

import openpyxl
from docx import Document

from app.importers import import_file


def test_import_xlsx_all_worksheets_and_rows():
    book = openpyxl.Workbook()
    first = book.active
    first.title = "มกราคม"
    first.append(["วันที่ส่ง", "บริษัท/ลูกค้า", "เลข EMS", "ค่าส่ง"])
    first.append(["1/2/2569", "Alpha Ltd.", "EE 111 111 1", 40])
    second = book.create_sheet("กุมภาพันธ์")
    second.append(["วันที่ส่ง", "บริษัท/ลูกค้า", "เลข EMS", "ค่าส่ง"])
    second.append(["2/2/2569", "Alpha Ltd.", "EE 222 222 2", 50])
    buffer = BytesIO()
    book.save(buffer)

    result = import_file("sample.xlsx", buffer.getvalue())
    assert result["total_rows"] == 2
    assert len(result["sheets"]) == 2
    assert [row["tracking"] for row in result["rows"]] == ["EE 111 111 1", "EE 222 222 2"]
    assert result["rows"][1]["date"] == "2026-02-02"


def test_import_docx_table():
    document = Document()
    table = document.add_table(rows=1, cols=3)
    for cell, value in zip(table.rows[0].cells, ["วันที่ส่ง", "บริษัท", "เลข EMS"]):
        cell.text = value
    row = table.add_row()
    for cell, value in zip(row.cells, ["1/2/2569", "Beta Trading", "EE 333 333 3"]):
        cell.text = value
    buffer = BytesIO()
    document.save(buffer)

    result = import_file("sample.docx", buffer.getvalue())
    assert result["total_rows"] == 1
    assert result["rows"][0]["company"] == "Beta Trading"
    assert result["rows"][0]["tracking"] == "EE 333 333 3"
