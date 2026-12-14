"""Monthly document/page summaries for the QScan Dashboard.

The Dashboard groups scanned documents by the **original file's Date modified**
(as shown in Windows Explorer), not by the document's printed/OCR date.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date, datetime
from typing import Iterable, List, Optional


UNKNOWN_MONTH = "Unknown"


@dataclass(frozen=True)
class MonthlyRow:
    month: str  # "YYYY-MM" or "Unknown"
    documents: int
    pages: int

    @property
    def label(self) -> str:
        return month_display(self.month)


def month_display(month: str) -> str:
    """Return a friendly label such as 'May 2026'."""
    if month == UNKNOWN_MONTH:
        return UNKNOWN_MONTH
    try:
        return datetime.strptime(month, "%Y-%m").strftime("%B %Y")
    except ValueError:
        return month


def _month_key(value) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m")
    if isinstance(value, date):
        return value.strftime("%Y-%m")
    return UNKNOWN_MONTH


def build_monthly_summary(documents: Iterable) -> List[MonthlyRow]:
    """Group documents by file Date modified.

    Each item may be a Document-like object or a dict with:
      - file_modified: date/datetime/None
      - page_count: int
    """
    buckets: dict[str, list[int]] = {}

    for doc in documents:
        if isinstance(doc, dict):
            modified = doc.get("file_modified")
            pages = doc.get("page_count", 0)
        else:
            modified = getattr(doc, "file_modified", None)
            pages = getattr(doc, "page_count", 0)

        try:
            pages = int(pages or 0)
        except (TypeError, ValueError):
            pages = 0

        key = _month_key(modified)
        bucket = buckets.setdefault(key, [0, 0])
        bucket[0] += 1
        bucket[1] += pages

    rows = [
        MonthlyRow(month=month, documents=counts[0], pages=counts[1])
        for month, counts in buckets.items()
    ]
    rows.sort(key=lambda row: (row.month == UNKNOWN_MONTH, row.month))
    return rows


def totals(rows: Iterable[MonthlyRow]) -> tuple[int, int]:
    documents = 0
    pages = 0
    for row in rows:
        documents += row.documents
        pages += row.pages
    return documents, pages


def export_monthly_csv(rows: Iterable[MonthlyRow], path: str) -> None:
    rows = list(rows)
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(["Month", "Documents", "Pages"])
        for row in rows:
            writer.writerow([row.label, row.documents, row.pages])
        documents, pages = totals(rows)
        writer.writerow(["Total", documents, pages])
