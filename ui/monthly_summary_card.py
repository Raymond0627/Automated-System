"""Beautiful Dashboard card for monthly scan volumes.

Groups documents by the original file's Windows Date modified. Documents are
counted immediately after Scan Folder; pages are filled after Run Pipeline.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from monthly_summary import MonthlyRow, export_monthly_csv, totals
from .styles import THEME_DARK, get_dashboard_card_style, get_palette_dict


class MonthlySummaryCard(QFrame):
    """Compact, styled monthly summary card for the Dashboard."""

    def __init__(self, theme: str = THEME_DARK, parent=None):
        super().__init__(parent)
        self._theme = theme
        self._rows: list[MonthlyRow] = []
        self._pages_available = False
        self.setObjectName("dashboard_card")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._build_ui()
        self.apply_theme(theme)
        self.set_rows([], False)

    def _build_ui(self) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        accent = QFrame()
        accent.setObjectName("monthlyAccent")
        accent.setFixedWidth(4)
        outer.addWidget(accent)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)
        outer.addWidget(content, 1)

        header = QHBoxLayout()
        header.setSpacing(10)

        self.icon_label = QLabel("▦")
        self.icon_label.setObjectName("monthlyIcon")
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_label.setFixedSize(30, 30)
        header.addWidget(self.icon_label)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        self.title_label = QLabel("Monthly Scan Summary")
        self.title_label.setObjectName("monthlyTitle")
        title_col.addWidget(self.title_label)

        self.subtitle_label = QLabel("Grouped by original file Date modified")
        self.subtitle_label.setObjectName("monthlySubtitle")
        title_col.addWidget(self.subtitle_label)
        header.addLayout(title_col)
        header.addStretch(1)

        self.export_btn = QPushButton("Export CSV")
        self.export_btn.setObjectName("monthlyExport")
        self.export_btn.setFixedHeight(28)
        self.export_btn.clicked.connect(self.export_csv)
        header.addWidget(self.export_btn)
        layout.addLayout(header)

        pills = QHBoxLayout()
        pills.setSpacing(8)
        self.docs_value = self._make_pill(pills, "DOCUMENTS")
        self.pages_value = self._make_pill(pills, "PAGES")
        self.months_value = self._make_pill(pills, "MONTHS")
        pills.addStretch(1)
        layout.addLayout(pills)

        self.table = QTableWidget(0, 4)
        self.table.setObjectName("monthlyTable")
        self.table.setHorizontalHeaderLabels(
            ["Month", "Documents", "Pages", "Volume"]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.setFrameShape(QFrame.Shape.NoFrame)
        self.table.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents
        )
        self.table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.ResizeToContents
        )
        self.table.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.Stretch
        )
        self.table.setFixedHeight(64)
        layout.addWidget(self.table)

        self.empty_label = QLabel(
            "Scan a folder to see how many documents fall in each month."
        )
        self.empty_label.setObjectName("monthlyEmpty")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setMinimumHeight(78)
        layout.addWidget(self.empty_label)

        self.footnote = QLabel("Pages fill in after Run Pipeline.")
        self.footnote.setObjectName("monthlyFootnote")
        layout.addWidget(self.footnote)

    def _make_pill(self, row: QHBoxLayout, caption: str) -> QLabel:
        pill = QFrame()
        pill.setObjectName("summaryPill")
        pill_layout = QHBoxLayout(pill)
        pill_layout.setContentsMargins(10, 5, 10, 5)
        pill_layout.setSpacing(6)

        label = QLabel(caption)
        label.setObjectName("pillLabel")
        pill_layout.addWidget(label)

        value = QLabel("0")
        value.setObjectName("pillValue")
        pill_layout.addWidget(value)
        row.addWidget(pill)
        return value

    def set_rows(self, rows: list[MonthlyRow], pages_available: bool) -> None:
        self._rows = list(rows)
        self._pages_available = bool(pages_available)

        documents, pages = totals(self._rows)
        known_months = sum(1 for row in self._rows if row.month != "Unknown")

        self.docs_value.setText(f"{documents:,}")
        self.pages_value.setText(f"{pages:,}" if pages_available else "—")
        self.months_value.setText(f"{known_months:,}")

        self.table.setRowCount(0)
        if self._rows:
            self.table.setRowCount(len(self._rows))
            max_docs = max((row.documents for row in self._rows), default=1) or 1
            for row_idx, row in enumerate(self._rows):
                month_item = QTableWidgetItem(row.label)
                month_item.setToolTip(row.month)
                self.table.setItem(row_idx, 0, month_item)

                docs_item = QTableWidgetItem(f"{row.documents:,}")
                docs_item.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
                self.table.setItem(row_idx, 1, docs_item)

                pages_item = QTableWidgetItem(
                    f"{row.pages:,}" if pages_available else "—"
                )
                pages_item.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
                self.table.setItem(row_idx, 2, pages_item)

                self.table.setCellWidget(
                    row_idx, 3, self._bar_widget(row.documents, max_docs)
                )
                self.table.setRowHeight(row_idx, 27)

            header_h = self.table.horizontalHeader().sizeHint().height()
            self.table.setFixedHeight(
                min(168, max(64, header_h + len(self._rows) * 27 + 6))
            )

        has_rows = bool(self._rows)
        self.table.setVisible(has_rows)
        self.empty_label.setVisible(not has_rows)
        self.footnote.setVisible(has_rows and not pages_available)
        self.export_btn.setEnabled(has_rows)

    def _bar_widget(self, value: int, maximum: int) -> QWidget:
        container = QWidget()
        layout = QHBoxLayout(container)
        layout.setContentsMargins(8, 0, 8, 0)
        bar = QProgressBar()
        bar.setObjectName("volumeBar")
        bar.setRange(0, max(1, maximum))
        bar.setValue(max(0, min(value, maximum)))
        bar.setTextVisible(False)
        bar.setFixedHeight(7)
        layout.addWidget(bar)
        return container

    def clear(self) -> None:
        self.set_rows([], False)

    def export_csv(self) -> None:
        if not self._rows:
            QMessageBox.information(
                self, "Monthly Summary", "Scan a folder first."
            )
            return

        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Monthly Summary",
            "monthly_summary.csv",
            "CSV files (*.csv)",
        )
        if not path:
            return

        try:
            export_monthly_csv(self._rows, path)
        except Exception as exc:
            QMessageBox.critical(
                self, "Export Failed", f"Could not write the CSV:\n{exc}"
            )
            return

        QMessageBox.information(
            self, "Export Complete", f"Monthly summary saved to:\n{path}"
        )

    def apply_theme(self, theme_name: str) -> None:
        self._theme = theme_name
        p = get_palette_dict(theme_name)

        self.setStyleSheet(
            get_dashboard_card_style(theme_name)
            + f"""
            QFrame#monthlyAccent {{
                background-color: {p['accent_primary']};
                border-top-left-radius: 10px;
                border-bottom-left-radius: 10px;
            }}
            QLabel#monthlyIcon {{
                background-color: {p['bg_card_hover']};
                color: {p['accent_primary']};
                border: 1px solid {p['border']};
                border-radius: 8px;
                font-size: 12pt;
                font-weight: 700;
            }}
            QLabel#monthlyTitle {{
                color: {p['text_main']};
                font-size: 11pt;
                font-weight: 700;
                background: transparent;
            }}
            QLabel#monthlySubtitle {{
                color: {p['text_faint']};
                font-size: 8pt;
                background: transparent;
            }}
            QPushButton#monthlyExport {{
                background-color: {p['bg_button']};
                color: #ffffff;
                border: none;
                border-radius: 5px;
                padding: 0 12px;
                font-size: 8pt;
                font-weight: 700;
            }}
            QPushButton#monthlyExport:hover {{
                background-color: {p['bg_button_hover']};
            }}
            QPushButton#monthlyExport:disabled {{
                background-color: {p['bg_tab']};
                color: {p['text_placeholder']};
            }}
            QFrame#summaryPill {{
                background-color: {p['bg_card_hover']};
                border: 1px solid {p['border']};
                border-radius: 7px;
            }}
            QLabel#pillLabel {{
                color: {p['text_faint']};
                font-size: 7pt;
                font-weight: 700;
                letter-spacing: 1px;
                background: transparent;
            }}
            QLabel#pillValue {{
                color: {p['text_main']};
                font-size: 12pt;
                font-weight: 700;
                background: transparent;
            }}
            QTableWidget#monthlyTable {{
                background-color: transparent;
                alternate-background-color: {p['bg_card_hover']};
                border: none;
                gridline-color: transparent;
                color: {p['text_main']};
                font-size: 8.5pt;
            }}
            QTableWidget#monthlyTable::item {{
                padding: 3px 6px;
                border: none;
            }}
            QHeaderView::section {{
                background-color: transparent;
                color: {p['text_faint']};
                border: none;
                border-bottom: 1px solid {p['border_subtle']};
                padding: 4px 6px;
                font-size: 7.5pt;
                font-weight: 700;
            }}
            QProgressBar#volumeBar {{
                background-color: {p['bg_input_alt']};
                border: none;
                border-radius: 3px;
            }}
            QProgressBar#volumeBar::chunk {{
                background-color: {p['accent_primary']};
                border-radius: 3px;
            }}
            QLabel#monthlyEmpty {{
                color: {p['text_faint']};
                font-size: 8.5pt;
                background: transparent;
            }}
            QLabel#monthlyFootnote {{
                color: {p['text_faint']};
                font-size: 7.5pt;
                background: transparent;
            }}
            """
        )
