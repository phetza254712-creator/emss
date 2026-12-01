from app.parsing import (
    find_trackings,
    normalize_company_name,
    normalize_tracking,
    parse_date,
    parse_matrix,
    parse_text,
)


def test_thai_buddhist_dates():
    assert parse_date("1/2/2569") == "2026-02-01"
    assert parse_date("2026-02-02") == "2026-02-02"
    assert parse_date("31/02/2569") == ""
    assert parse_date("29/2/2568") == "2025-02-29" or parse_date("29/2/2568") == ""


def test_normalize_tracking_spaces_and_hyphens():
    assert normalize_tracking("EE 555 555 5") == "EE5555555"
    assert find_trackings("เลข EMS: EE 555 555 5") == ["EE5555555"]
    assert find_trackings("เบอร์ผู้รับ 0812345678") == []


def test_read_thai_excel_header_rows():
    matrix = [
        ["วัน เดือน ปี", "ชื่อบริษัท/ลูกค้า", "เลขEMS", "ค่าส่ง", "ชื่อผู้รับ", "เบอร์โทรผู้รับ"],
        ["1/2/2569", "B.R.A. Trading", "EE 555 555 5", "45", "Somchai", "0812345678"],
        ["2/2/2569", "B.R.A. Trading", "EE 666 666 6", "50", "Somsri", "0891234567"],
    ]
    parsed = parse_matrix(matrix, source_file="sample.xlsx", sheet_name="Sheet1")
    assert len(parsed["rows"]) == 2
    assert parsed["rows"][0]["date"] == "2026-02-01"
    assert parsed["rows"][0]["company"] == "B.R.A. Trading"
    assert parsed["rows"][0]["tracking"] == "EE 555 555 5"
    assert parsed["rows"][0]["cost"] == "45"
    assert parsed["rows"][0]["recipient_phone"] == "0812345678"


def test_company_legal_suffix_variants_group_key():
    assert normalize_company_name("บริษัท B.R.A. Trading จำกัด") == normalize_company_name("BRA Trading")


def test_parse_text_labels_and_ems():
    text = "วันที่ส่ง: 1/2/2569\nบริษัท: B.R.A. Trading จำกัด\nเลข EMS: EE 555 555 5\nชื่อผู้รับ: Somchai\nเบอร์โทรผู้รับ: 0812345678\nค่าส่ง: 45 บาท"
    rows = parse_text(text, source_file="receipt.txt")
    assert len(rows) == 1
    assert rows[0]["date"] == "2026-02-01"
    assert rows[0]["company"] == "B.R.A. Trading จำกัด"
    assert rows[0]["tracking"] == "EE5555555"
    assert rows[0]["cost"] == "45"
    assert rows[0]["recipient_phone"] == "0812345678"


def test_unclassified_nonempty_rows_are_preserved():
    matrix = [["หัวข้อ", "ข้อมูลแปลก"], ["x", "y"], ["", ""]]
    result = parse_matrix(matrix)
    assert result["total_non_empty_rows"] >= 1
    assert result["unclassified"] or result["rows"]
