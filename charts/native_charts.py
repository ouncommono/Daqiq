"""Pure QPainter high-DPI RTL interactive charts (zero matplotlib / QtCharts)."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from utils.printing import fmt_digits_for_lang, to_ascii_digits, to_persian_digits

_PALETTE_LIGHT = (
    "#2563eb",
    "#059669",
    "#d97706",
    "#7c3aed",
    "#db2777",
    "#0891b2",
    "#dc2626",
    "#4f46e5",
    "#65a30d",
    "#ea580c",
)

_PALETTE_DARK = (
    "#60a5fa",
    "#34d399",
    "#fbbf24",
    "#a78bfa",
    "#f472b6",
    "#22d3ee",
    "#f87171",
    "#818cf8",
    "#a3e635",
    "#fb923c",
)


def format_compact_number(val: float, language: str = "fa") -> str:
    """Smart axis scaling without cramped decimals (هزار/میلیون/میلیارد or K/M/B)."""
    sign = "-" if val < 0 else ""
    abs_v = abs(float(val))
    is_en = str(language or "fa").lower().startswith("en")
    if abs_v >= 1_000_000_000:
        num = abs_v / 1_000_000_000.0
        unit = "B" if is_en else " میلیارد"
        txt = f"{num:.1f}".rstrip("0").rstrip(".") + unit
    elif abs_v >= 1_000_000:
        num = abs_v / 1_000_000.0
        unit = "M" if is_en else " میلیون"
        txt = f"{num:.1f}".rstrip("0").rstrip(".") + unit
    elif abs_v >= 1_000:
        num = abs_v / 1_000.0
        unit = "K" if is_en else " هزار"
        txt = f"{num:.1f}".rstrip("0").rstrip(".") + unit
    else:
        txt = f"{int(round(abs_v)):,}"
    return fmt_digits_for_lang(f"{sign}{txt}", language)


def format_persian_compact_number(val: float, is_currency: bool = True) -> str:
    """Backwards-compatible Persian compact axis formatter."""
    return format_compact_number(val, language="fa")


def format_exact_value(val: float, unit_label: str = "تومان", language: str = "fa") -> str:
    is_en = str(language or "fa").lower().startswith("en")
    num = int(round(val))
    clean_unit = ("Toman" if unit_label == "تومان" else unit_label) if is_en else unit_label
    suffix = f" {clean_unit}" if clean_unit else ""
    return fmt_digits_for_lang(f"{num:,}{suffix}", language)


def format_exact_value_fa(val: float, unit_label: str = "تومان") -> str:
    return format_exact_value(val, unit_label=unit_label, language="fa")


class NativeChartWidget(QWidget):
    """High-DPI RTL/LTR native QPainter chart canvas supporting Bar, HBar, Line/Area, and Donut."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._language: str = "fa"
        self.setLayoutDirection(Qt.RightToLeft)
        self.setMouseTracking(True)
        self.setMinimumHeight(340)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self._title: str = "نمودار تحلیلی"
        self._subtitle: str = ""
        self._chart_type: str = "bar"  # bar | hbar | line | donut
        self._series: List[Dict[str, Any]] = []
        self._unit_label: str = "تومان"
        self._dark: bool = False
        self._hovered_index: int = -1
        self._hit_regions: List[Tuple[int, QRectF, str]] = []
        self._wedge_centers: List[Tuple[int, QPointF, float, float, float, float, str]] = []

    def set_language(self, language: str) -> None:
        self._language = "en" if str(language or "fa").lower().startswith("en") else "fa"
        self.setLayoutDirection(Qt.LeftToRight if self._language == "en" else Qt.RightToLeft)
        self.update()

    def set_dark_theme(self, dark: bool) -> None:
        self._dark = bool(dark)
        self.update()

    def set_data(
        self,
        *,
        title: str,
        subtitle: str = "",
        chart_type: str = "bar",
        items: Sequence[Dict[str, Any]],
        unit_label: str = "تومان",
        language: Optional[str] = None,
    ) -> None:
        """Update chart series items: [{'label': str, 'value': float, 'extra': str?}]."""
        if language is None:
            try:
                from utils.i18n import get_active_language
                language = get_active_language()
            except Exception:
                language = self._language
        self._language = "en" if str(language or "fa").lower().startswith("en") else "fa"
        self.setLayoutDirection(Qt.LeftToRight if self._language == "en" else Qt.RightToLeft)
        self._title = str(title or "").strip()
        self._subtitle = str(subtitle or "").strip()
        self._chart_type = str(chart_type or "bar").strip().lower()
        self._unit_label = str(unit_label or "").strip()
        default_lbl_prefix = "Item" if self._language == "en" else "مورد"
        clean_items: List[Dict[str, Any]] = []
        for idx, item in enumerate(items or []):
            clean_items.append({
                "label": str(item.get("label") or f"{default_lbl_prefix} {idx + 1}").strip(),
                "value": float(item.get("value") or 0),
                "extra": str(item.get("extra") or "").strip(),
            })
        self._series = clean_items
        self._hovered_index = -1
        self.update()

    def _palette(self) -> Tuple[str, ...]:
        return _PALETTE_DARK if self._dark else _PALETTE_LIGHT

    def _theme_tokens(self) -> Dict[str, QColor]:
        if self._dark:
            return {
                "bg": QColor("#111827"),
                "card": QColor("#1f2937"),
                "border": QColor("#374151"),
                "grid": QColor("#2d3a4f"),
                "axis": QColor("#64748b"),
                "text": QColor("#f1f5f9"),
                "muted": QColor("#94a3b8"),
                "highlight": QColor(255, 255, 255, 45),
            }
        return {
            "bg": QColor("#ffffff"),
            "card": QColor("#ffffff"),
            "border": QColor("#cbd5e1"),
            "grid": QColor("#e2e8f0"),
            "axis": QColor("#64748b"),
            "text": QColor("#0f172a"),
            "muted": QColor("#475569"),
            "highlight": QColor(37, 99, 235, 30),
        }

    def render_to_painter(self, p: QPainter, width: int, height: int, print_bw: bool = False) -> None:
        """Render the complete chart onto any QPainter (widget screen or offscreen PNG/print)."""
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)

        if print_bw:
            tokens = {
                "bg": QColor("#ffffff"),
                "card": QColor("#ffffff"),
                "border": QColor("#000000"),
                "grid": QColor("#cccccc"),
                "axis": QColor("#000000"),
                "text": QColor("#000000"),
                "muted": QColor("#222222"),
                "highlight": QColor(0, 0, 0, 20),
            }
            palette = ("#111111", "#3b3b3b", "#666666", "#888888", "#262626", "#525252")
        else:
            tokens = self._theme_tokens()
            palette = self._palette()

        self._hit_regions = []
        self._wedge_centers = []

        # Background card
        rect = QRectF(0, 0, max(200, width), max(180, height))
        p.fillRect(rect, tokens["card"])
        p.setPen(QPen(tokens["border"], 1.2))
        p.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 10, 10)

        is_en = self._language == "en"
        # Header area
        pad = 16.0
        title_font = QFont("Segoe UI" if is_en else ("B Titr" if print_bw else "Tahoma"), 12, QFont.Bold)
        sub_font = QFont("Segoe UI" if is_en else "Tahoma", 9)
        p.setFont(title_font)
        p.setPen(tokens["text"])
        title_rect = QRectF(pad, 10, width - 2 * pad, 24)
        title_align = (Qt.AlignLeft if is_en else Qt.AlignRight) | Qt.AlignVCenter
        p.drawText(title_rect, title_align, fmt_digits_for_lang(self._title, self._language))

        top_offset = 40.0
        if self._subtitle:
            p.setFont(sub_font)
            p.setPen(tokens["muted"])
            p.drawText(
                QRectF(pad, 34, width - 2 * pad, 18),
                title_align,
                fmt_digits_for_lang(self._subtitle, self._language),
            )
            top_offset = 56.0

        # Empty state check
        has_nonzero = bool(self._series) and any(abs(float(x["value"])) > 0 for x in self._series)
        if not self._series or not has_nonzero:
            empty_rect = QRectF(pad, top_offset, width - 2 * pad, height - top_offset - pad)
            p.setFont(QFont("Segoe UI" if is_en else "Tahoma", 11, QFont.Bold))
            p.setPen(tokens["muted"])
            empty_msg = (
                "No data available for the selected range or filter."
                if is_en
                else "داده‌ای برای نمایش در بازه یا فیلتر انتخاب‌شده وجود ندارد."
            )
            p.drawText(
                empty_rect,
                Qt.AlignCenter | Qt.TextWordWrap,
                empty_msg,
            )
            p.restore()
            return

        plot_rect = QRectF(pad, top_offset + 6, width - 2 * pad, max(80.0, height - top_offset - pad - 10))
        ctype = self._chart_type
        if ctype == "hbar":
            self._draw_hbar(p, plot_rect, tokens, palette)
        elif ctype == "line":
            self._draw_line(p, plot_rect, tokens, palette)
        elif ctype == "donut":
            self._draw_donut(p, plot_rect, tokens, palette)
        else:
            self._draw_vbar(p, plot_rect, tokens, palette)

        p.restore()

    @staticmethod
    def _nice_bound(mag_val: float) -> float:
        if mag_val <= 0:
            return 1.0
        mag = 10.0 ** math.floor(math.log10(mag_val))
        norm = mag_val / mag
        for step in (1.2, 1.5, 2.0, 2.5, 5.0, 8.0, 10.0):
            if norm <= step:
                return step * mag
        return 10.0 * mag

    def _nice_value_range(self) -> Tuple[float, float]:
        vals = [float(item["value"]) for item in self._series]
        if not vals:
            return 0.0, 1.0
        mn = min(vals)
        mx = max(vals)
        y_max = self._nice_bound(mx) if mx > 0 else 0.0
        y_min = -self._nice_bound(abs(mn)) if mn < 0 else 0.0
        if y_max <= y_min:
            y_max = y_min + 1.0
        return y_min, y_max

    def _nice_max_value(self) -> float:
        return self._nice_value_range()[1]

    def _format_series_label(self, label: str) -> str:
        """Keep product/technical model codes in ASCII digits."""
        return to_ascii_digits(label)

    def _draw_vbar(self, p: QPainter, area: QRectF, tokens: Dict[str, QColor], palette: Tuple[str, ...]) -> None:
        is_en = self._language == "en"
        left_margin = 76.0
        bottom_margin = 52.0
        right_margin = 14.0
        chart = QRectF(
            area.left() + left_margin,
            area.top() + 8.0,
            max(60.0, area.width() - left_margin - right_margin),
            max(50.0, area.height() - bottom_margin - 8.0),
        )
        y_min, y_max = self._nice_value_range()
        span = max(1e-9, y_max - y_min)
        zero_y = chart.bottom() - ((0.0 - y_min) / span) * chart.height()
        ticks = 4
        p.setFont(QFont("Segoe UI" if is_en else "Tahoma", 8))
        for i in range(ticks + 1):
            frac = i / ticks
            val_tick = y_min + frac * span
            y = chart.bottom() - frac * chart.height()
            is_zero = abs(val_tick) < 1e-6
            p.setPen(QPen(tokens["axis"] if is_zero else tokens["grid"], 1.2 if is_zero else 1.0, Qt.SolidLine if is_zero else Qt.DashLine))
            p.drawLine(QPointF(chart.left(), y), QPointF(chart.right(), y))
            lbl = format_compact_number(val_tick, self._language)
            p.setPen(tokens["muted"])
            p.drawText(QRectF(area.left(), y - 10, left_margin - 8, 20), Qt.AlignLeft | Qt.AlignVCenter, lbl)

        n = len(self._series)
        slot_w = chart.width() / max(1, n)
        bar_w = min(56.0, max(10.0, slot_w * 0.58))
        val_word = "Value" if is_en else "مقدار"
        for idx, item in enumerate(self._series):
            x_center = (chart.left() + (idx + 0.5) * slot_w) if is_en else (chart.right() - (idx + 0.5) * slot_w)
            val = float(item["value"])
            val_y = chart.bottom() - ((val - y_min) / span) * chart.height()
            top_y = min(zero_y, val_y)
            bar_h = abs(zero_y - val_y)
            if abs(val) > 0 and bar_h < 2.0:
                bar_h = 2.0
                top_y = zero_y - 2.0 if val > 0 else zero_y
            bar_rect = QRectF(x_center - bar_w / 2.0, top_y, bar_w, bar_h)

            col = QColor("#dc2626" if val < 0 and not self._dark else ("#f87171" if val < 0 else palette[idx % len(palette)]))
            if idx == self._hovered_index:
                p.fillRect(QRectF(x_center - slot_w / 2.0, chart.top(), slot_w, chart.height()), tokens["highlight"])
                col = col.lighter(115)

            path = QPainterPath()
            r = min(5.0, bar_w / 2.0, bar_rect.height())
            path.addRoundedRect(bar_rect, r, r)
            p.fillPath(path, QBrush(col))

            if slot_w >= 46:
                p.setFont(QFont("Segoe UI" if is_en else "Tahoma", 7))
                p.setPen(tokens["text"])
                lbl_y = max(area.top(), bar_rect.top() - 18) if val >= 0 else min(chart.bottom() - 16, bar_rect.bottom() + 2)
                p.drawText(
                    QRectF(x_center - slot_w / 2.0, lbl_y, slot_w, 16),
                    Qt.AlignCenter,
                    format_compact_number(val, self._language),
                )

            p.setFont(QFont("Segoe UI" if is_en else "Tahoma", 8))
            p.setPen(tokens["text"])
            lbl = self._format_series_label(item["label"])
            fm = p.fontMetrics()
            elided = fm.elidedText(lbl, Qt.ElideRight, int(max(28.0, slot_w - 6)))
            p.drawText(
                QRectF(x_center - slot_w / 2.0 + 2, chart.bottom() + 4, max(24.0, slot_w - 4), bottom_margin - 6),
                Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap,
                elided,
            )

            tip = f"{lbl}\n{val_word}: {format_exact_value(val, self._unit_label, self._language)}"
            if item.get("extra"):
                tip += f"\n{fmt_digits_for_lang(item['extra'], self._language)}"
            self._hit_regions.append((idx, QRectF(x_center - slot_w / 2.0, chart.top(), slot_w, chart.height()), tip))

    def _draw_hbar(self, p: QPainter, area: QRectF, tokens: Dict[str, QColor], palette: Tuple[str, ...]) -> None:
        is_en = self._language == "en"
        label_col_w = min(190.0, area.width() * 0.34)
        value_col_w = 88.0
        chart = QRectF(
            area.left() + (label_col_w + 8.0 if is_en else value_col_w),
            area.top() + 8.0,
            max(60.0, area.width() - label_col_w - value_col_w - 8.0),
            max(50.0, area.height() - 18.0),
        )
        x_min, x_max = self._nice_value_range()
        span = max(1e-9, x_max - x_min)
        n = len(self._series)
        row_h = chart.height() / max(1, n)
        bar_h = min(28.0, max(8.0, row_h * 0.56))
        val_word = "Value" if is_en else "مقدار"

        for idx, item in enumerate(self._series):
            y_center = chart.top() + (idx + 0.5) * row_h
            val = float(item["value"])
            if is_en:
                zero_x = chart.left() + ((0.0 - x_min) / span) * chart.width()
                val_x = chart.left() + ((val - x_min) / span) * chart.width()
            else:
                zero_x = chart.right() - ((0.0 - x_min) / span) * chart.width()
                val_x = chart.right() - ((val - x_min) / span) * chart.width()
            bar_w = abs(val_x - zero_x)
            if abs(val) > 0 and bar_w < 2.0:
                bar_w = 2.0
            bar_left = min(zero_x, val_x)
            bar_rect = QRectF(bar_left, y_center - bar_h / 2.0, bar_w, bar_h)

            if idx == self._hovered_index:
                p.fillRect(QRectF(area.left(), y_center - row_h / 2.0, area.width(), row_h), tokens["highlight"])

            col = QColor("#dc2626" if val < 0 and not self._dark else ("#f87171" if val < 0 else palette[idx % len(palette)]))
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(bar_rect, 4, 4)

            p.setFont(QFont("Segoe UI" if is_en else "Tahoma", 8))
            p.setPen(tokens["text"])
            fm = p.fontMetrics()
            lbl = self._format_series_label(item["label"])
            elided = fm.elidedText(lbl, Qt.ElideRight, int(label_col_w - 8))
            if is_en:
                p.drawText(QRectF(area.left(), y_center - row_h / 2.0, label_col_w - 6, row_h), Qt.AlignLeft | Qt.AlignVCenter, elided)
                p.setPen(tokens["muted"])
                p.drawText(QRectF(chart.right() + 6, y_center - row_h / 2.0, value_col_w - 6, row_h), Qt.AlignRight | Qt.AlignVCenter, format_compact_number(val, self._language))
            else:
                p.drawText(QRectF(chart.right() + 6, y_center - row_h / 2.0, label_col_w - 6, row_h), Qt.AlignRight | Qt.AlignVCenter, elided)
                p.setPen(tokens["muted"])
                p.drawText(QRectF(area.left(), y_center - row_h / 2.0, value_col_w - 6, row_h), Qt.AlignLeft | Qt.AlignVCenter, format_compact_number(val, self._language))

            tip = f"{lbl}\n{val_word}: {format_exact_value(val, self._unit_label, self._language)}"
            if item.get("extra"):
                tip += f"\n{fmt_digits_for_lang(item['extra'], self._language)}"
            self._hit_regions.append((idx, QRectF(area.left(), y_center - row_h / 2.0, area.width(), row_h), tip))

    def _draw_line(self, p: QPainter, area: QRectF, tokens: Dict[str, QColor], palette: Tuple[str, ...]) -> None:
        is_en = self._language == "en"
        left_margin = 76.0
        bottom_margin = 44.0
        right_margin = 18.0
        chart = QRectF(
            area.left() + left_margin,
            area.top() + 10.0,
            max(60.0, area.width() - left_margin - right_margin),
            max(50.0, area.height() - bottom_margin - 10.0),
        )
        y_min, y_max = self._nice_value_range()
        span = max(1e-9, y_max - y_min)
        zero_y = chart.bottom() - ((0.0 - y_min) / span) * chart.height()
        ticks = 4
        p.setFont(QFont("Segoe UI" if is_en else "Tahoma", 8))
        for i in range(ticks + 1):
            frac = i / ticks
            val_tick = y_min + frac * span
            y = chart.bottom() - frac * chart.height()
            is_zero = abs(val_tick) < 1e-6
            p.setPen(QPen(tokens["axis"] if is_zero else tokens["grid"], 1.2 if is_zero else 1.0, Qt.SolidLine if is_zero else Qt.DashLine))
            p.drawLine(QPointF(chart.left(), y), QPointF(chart.right(), y))
            p.setPen(tokens["muted"])
            p.drawText(
                QRectF(area.left(), y - 10, left_margin - 8, 20),
                Qt.AlignLeft | Qt.AlignVCenter,
                format_compact_number(val_tick, self._language),
            )

        n = len(self._series)
        pts: List[QPointF] = []
        for idx, item in enumerate(self._series):
            x = chart.left() + (chart.width() * 0.5 if n == 1 else (idx / max(1, n - 1)) * chart.width())
            val = float(item["value"])
            y = chart.bottom() - ((val - y_min) / span) * chart.height()
            pts.append(QPointF(x, y))

        line_color = QColor(palette[0])
        if len(pts) >= 2:
            fill_path = QPainterPath(QPointF(pts[0].x(), zero_y))
            for pt in pts:
                fill_path.lineTo(pt)
            fill_path.lineTo(QPointF(pts[-1].x(), zero_y))
            fill_path.closeSubpath()
            grad = QLinearGradient(0, chart.top(), 0, chart.bottom())
            c_top = QColor(line_color)
            c_top.setAlpha(75)
            c_bot = QColor(line_color)
            c_bot.setAlpha(6)
            grad.setColorAt(0.0, c_top)
            grad.setColorAt(1.0, c_bot)
            p.fillPath(fill_path, grad)

            stroke = QPainterPath(pts[0])
            for pt in pts[1:]:
                stroke.lineTo(pt)
            p.setPen(QPen(line_color, 2.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(stroke)

        step_label = max(1, (n + 7) // 8)
        slot_w = chart.width() / max(1, n)
        val_word = "Value" if is_en else "مقدار"
        for idx, (pt, item) in enumerate(zip(pts, self._series)):
            is_hov = idx == self._hovered_index
            r = 6.0 if is_hov else 3.8
            p.setPen(QPen(tokens["card"], 1.5))
            p.setBrush(line_color.lighter(120) if is_hov else line_color)
            p.drawEllipse(pt, r, r)
            if is_hov:
                p.setPen(QPen(tokens["grid"], 1, Qt.DashLine))
                p.drawLine(QPointF(pt.x(), chart.top()), QPointF(pt.x(), chart.bottom()))

            if idx % step_label == 0 or idx == n - 1:
                p.setFont(QFont("Segoe UI" if is_en else "Tahoma", 7))
                p.setPen(tokens["muted"])
                p.drawText(
                    QRectF(pt.x() - 38, chart.bottom() + 4, 76, 22),
                    Qt.AlignCenter,
                    fmt_digits_for_lang(item["label"], self._language),
                )

            tip = f"{self._format_series_label(item['label'])}\n{val_word}: {format_exact_value(item['value'], self._unit_label, self._language)}"
            if item.get("extra"):
                tip += f"\n{fmt_digits_for_lang(item['extra'], self._language)}"
            self._hit_regions.append((idx, QRectF(pt.x() - max(10.0, slot_w / 2.0), chart.top(), max(20.0, slot_w), chart.height()), tip))

    def _draw_donut(self, p: QPainter, area: QRectF, tokens: Dict[str, QColor], palette: Tuple[str, ...]) -> None:
        is_en = self._language == "en"
        total = sum(max(0.0, float(x["value"])) for x in self._series)
        if total <= 0:
            return
        legend_w = min(260.0, area.width() * 0.42)
        if is_en:
            legend_x = area.left() + 8.0
            pie_box = QRectF(area.left() + legend_w + 16, area.top() + 8, max(80.0, area.width() - legend_w - 24), area.height() - 16)
        else:
            legend_x = area.right() - legend_w
            pie_box = QRectF(area.left() + 12, area.top() + 8, max(80.0, area.width() - legend_w - 24), area.height() - 16)
        side = min(pie_box.width(), pie_box.height()) * 0.88
        center = pie_box.center()
        pie_rect = QRectF(center.x() - side / 2.0, center.y() - side / 2.0, side, side)

        start_deg = 90.0
        legend_top = area.top() + 12.0
        row_h = min(26.0, (area.height() - 20.0) / max(1, len(self._series)))
        share_word = "Share" if is_en else "سهم"
        amt_word = "Amount" if is_en else "مبلغ"
        tot_word = "Total" if is_en else "کل"

        for idx, item in enumerate(self._series):
            val = max(0.0, float(item["value"]))
            span_deg = (val / total) * 360.0
            col = QColor(palette[idx % len(palette)])
            if idx == self._hovered_index:
                col = col.lighter(115)

            p.setPen(QPen(tokens["card"], 1.5))
            p.setBrush(col)
            draw_rect = pie_rect.adjusted(-4, -4, 4, 4) if idx == self._hovered_index else pie_rect
            p.drawPie(draw_rect, int(round(start_deg * 16)), int(round(-span_deg * 16)))

            lbl = self._format_series_label(item["label"])
            pct_str = fmt_digits_for_lang(f"{(val / total) * 100:.1f}%", self._language)
            tip = (
                f"{lbl}\n"
                f"{share_word}: {pct_str}\n"
                f"{amt_word}: {format_exact_value(val, self._unit_label, self._language)}"
            )
            if item.get("extra"):
                tip += f"\n{fmt_digits_for_lang(item['extra'], self._language)}"
            self._wedge_centers.append((idx, center, side * 0.24, side * 0.52, start_deg, span_deg, tip))
            start_deg -= span_deg

            ly = legend_top + idx * row_h
            swatch_x = (legend_x + 6) if is_en else (legend_x + legend_w - 18)
            swatch = QRectF(swatch_x, ly + (row_h - 12) / 2.0, 12, 12)
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(swatch, 3, 3)

            p.setFont(QFont("Segoe UI" if is_en else "Tahoma", 8))
            p.setPen(tokens["text"])
            fm = p.fontMetrics()
            lbl_max = int(max(40.0, legend_w - 86))
            elided = fm.elidedText(lbl, Qt.ElideRight, lbl_max)
            if is_en:
                p.drawText(QRectF(legend_x + 24, ly, legend_w - 80, row_h), Qt.AlignLeft | Qt.AlignVCenter, elided)
                p.setPen(tokens["muted"])
                p.drawText(QRectF(legend_x + legend_w - 54, ly, 54, row_h), Qt.AlignRight | Qt.AlignVCenter, pct_str)
            else:
                p.drawText(QRectF(legend_x + 56, ly, legend_w - 80, row_h), Qt.AlignRight | Qt.AlignVCenter, elided)
                p.setPen(tokens["muted"])
                p.drawText(QRectF(legend_x, ly, 54, row_h), Qt.AlignLeft | Qt.AlignVCenter, pct_str)
            self._hit_regions.append((idx, QRectF(legend_x, ly, legend_w, row_h), tip))

        hole_r = side * 0.27
        hole_rect = QRectF(center.x() - hole_r, center.y() - hole_r, hole_r * 2.0, hole_r * 2.0)
        p.setPen(Qt.NoPen)
        p.setBrush(tokens["card"])
        p.drawEllipse(hole_rect)
        p.setFont(QFont("Segoe UI" if is_en else "Tahoma", 8, QFont.Bold))
        p.setPen(tokens["text"])
        p.drawText(hole_rect, Qt.AlignCenter, f"{tot_word}\n{format_compact_number(total, self._language)}")

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        self.render_to_painter(painter, self.width(), self.height(), print_bw=False)
        painter.end()

    def mouseMoveEvent(self, event) -> None:
        pos = event.position()
        hit_idx = -1
        hit_tip = ""
        for idx, rect, tip in self._hit_regions:
            if rect.contains(pos):
                hit_idx = idx
                hit_tip = tip
                break
        if hit_idx < 0 and self._wedge_centers:
            for item in self._wedge_centers:
                idx, center, r_in, r_out, start_deg, span_deg, tip = item
                dx = pos.x() - center.x()
                dy = center.y() - pos.y()
                dist = math.hypot(dx, dy)
                if r_in <= dist <= r_out:
                    ang = (math.degrees(math.atan2(dy, dx))) % 360.0
                    # Wedges sweep clockwise from start_deg
                    offset = (start_deg - ang) % 360.0
                    if 0.0 <= offset <= abs(span_deg):
                        hit_idx = idx
                        hit_tip = tip
                        break

        if hit_idx != self._hovered_index:
            self._hovered_index = hit_idx
            self.update()
        if hit_idx >= 0 and hit_tip:
            QToolTip.showText(event.globalPosition().toPoint(), hit_tip, self)
        else:
            QToolTip.hideText()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        if self._hovered_index != -1:
            self._hovered_index = -1
            self.update()
        QToolTip.hideText()
        super().leaveEvent(event)

    def render_png_bytes(self, width: int = 2400, height: int = 1150, print_bw: bool = False) -> bytes:
        """Render the chart crisp & standalone (>= 2400px high-res) to PNG bytes (for Word/Print/PNG export)."""
        out_w = max(2400, int(width or 2400))
        ratio = max(0.35, float(height or 1150) / max(1.0, float(width or 2400)))
        out_h = max(1080, int(round(out_w * ratio)))
        logical_w = 1080
        logical_h = max(480, int(round(logical_w * (out_h / out_w))))
        pm = QPixmap(out_w, out_h)
        pm.fill(Qt.white if print_bw else self._theme_tokens()["card"])
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.scale(out_w / float(logical_w), out_h / float(logical_h))
        self.render_to_painter(p, logical_w, logical_h, print_bw=print_bw)
        p.end()
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        pm.save(buf, "PNG")
        return bytes(buf.data())
