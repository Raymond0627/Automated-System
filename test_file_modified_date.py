import os
from datetime import date, datetime

from date_extractor import DateResult, apply_file_modified_date


def test_apply_file_modified_date_overrides_date_and_preserves_scan_data(tmp_path):
    pdf = tmp_path / "sample.pdf"
    pdf.write_bytes(b"not a real pdf")
    timestamp = datetime(2026, 5, 7, 13, 18, 46).timestamp()
    os.utime(pdf, (timestamp, timestamp))

    result = DateResult(
        date=None,
        confidence=0,
        method="tesseract_heuristic",
        candidates=[],
        raw_ocr_text="OCR text",
        blank_pages=[2, 3],
        all_blank=False,
    )

    overridden = apply_file_modified_date(result, str(pdf))

    assert overridden.date == date(2026, 5, 7)
    assert overridden.confidence == 100
    assert overridden.method == "file_modified"
    assert overridden.blank_pages == [2, 3]
    assert overridden.raw_ocr_text == "OCR text"


def test_apply_file_modified_date_handles_missing_file():
    result = DateResult(
        date=date(1991, 8, 22),
        confidence=70,
        method="tesseract_heuristic",
        candidates=[],
        raw_ocr_text="",
    )

    unchanged = apply_file_modified_date(result, "Z:/does/not/exist.pdf")

    assert unchanged.date == date(1991, 8, 22)
    assert unchanged.confidence == 70
