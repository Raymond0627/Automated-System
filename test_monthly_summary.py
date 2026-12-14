from datetime import date

from monthly_summary import (
    MonthlyRow,
    build_monthly_summary,
    export_monthly_csv,
    month_display,
    totals,
)


def test_build_monthly_summary_groups_and_sorts():
    docs = [
        {"file_modified": date(2026, 5, 7), "page_count": 10},
        {"file_modified": date(2026, 5, 11), "page_count": 20},
        {"file_modified": date(2026, 6, 1), "page_count": 5},
        {"file_modified": date(2026, 4, 2), "page_count": 7},
        {"file_modified": None, "page_count": 3},
    ]

    rows = build_monthly_summary(docs)

    assert rows == [
        MonthlyRow("2026-04", 1, 7),
        MonthlyRow("2026-05", 2, 30),
        MonthlyRow("2026-06", 1, 5),
        MonthlyRow("Unknown", 1, 3),
    ]


def test_month_display():
    assert month_display("2026-05") == "May 2026"
    assert month_display("Unknown") == "Unknown"


def test_totals():
    rows = [
        MonthlyRow("2026-05", 2, 30),
        MonthlyRow("2026-06", 1, 5),
    ]

    assert totals(rows) == (3, 35)


def test_export_monthly_csv(tmp_path):
    rows = [
        MonthlyRow("2026-05", 2, 30),
        MonthlyRow("2026-06", 1, 5),
    ]
    target = tmp_path / "summary.csv"

    export_monthly_csv(rows, str(target))

    text = target.read_text(encoding="utf-8-sig")
    assert "Month,Documents,Pages" in text
    assert "May 2026,2,30" in text
    assert "June 2026,1,5" in text
    assert "Total,3,35" in text
