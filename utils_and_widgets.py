# utils_and_widgets.py
import os
import sys
import datetime
import re
import weakref
import html
import jdatetime

def resource_path(relative_path: str) -> str:
    """Get absolute path to resource, works for dev, Nuitka standalone, and Nuitka onefile."""
    # 1. Check relative to sys.executable (Nuitka compiled standalone/onefile)
    try:
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        candidate = os.path.normpath(os.path.join(exe_dir, relative_path))
        if os.path.exists(candidate):
            return candidate
    except Exception:
        pass

    # 2. Legacy extraction directory (_MEIPASS fallback if present)
    if hasattr(sys, "_MEIPASS"):
        candidate = os.path.normpath(os.path.join(sys._MEIPASS, relative_path))
        if os.path.exists(candidate):
            return candidate

    # 3. Source directory relative to this file
    base_path = os.path.dirname(os.path.abspath(__file__))
    candidate = os.path.normpath(os.path.join(base_path, relative_path))
    if os.path.exists(candidate):
        return candidate

    return os.path.normpath(os.path.join(base_path, relative_path))

from PySide6.QtWidgets import (
    QWidget,
    QHBoxLayout,
    QVBoxLayout,
    QLineEdit,
    QPushButton,
    QLabel,
    QComboBox,
    QCompleter,
    QDialog,
    QGridLayout,
    QSpinBox,
    QGroupBox,
    QFormLayout,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QListWidget,
    QAbstractItemView,
    QFrame,
    QStackedWidget,
    QToolButton,
    QCheckBox,
    QDialogButtonBox,
    QTabWidget,
    QHeaderView,
    QMessageBox,
)
from PySide6.QtCore import (
    Qt,
    Signal,
    QEvent,
    QModelIndex,
    QSortFilterProxyModel,
    QPropertyAnimation,
    QEasingCurve,
    QAbstractAnimation,
    QTimer,
    QPoint,
    QRect,
)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIntValidator, QPalette
from PySide6.QtWidgets import QApplication, QSizePolicy
from utils import settlement as settlement_domain
from utils import pricing as pricing_domain


def _qt_is_valid(obj) -> bool:
    """Safely check whether a Shiboken/Qt C++ wrapper is still alive before accessing methods."""
    if obj is None:
        return False
    try:
        import shiboken6
        return bool(shiboken6.isValid(obj))
    except Exception:
        return True


qt_is_valid = _qt_is_valid


def resolve_active_dark_theme(parent=None, db=None, default: bool = False) -> bool:
    """Resolve active Light/Dark theme from db, ancestor widget, or persisted app_config.json."""
    if db is not None and isinstance(getattr(db, "cfg", None), dict):
        return str(db.cfg.get("theme", "light")).strip().lower() == "dark"
    node = parent
    visited = set()
    while _qt_is_valid(node) and id(node) not in visited:
        visited.add(id(node))
        try:
            explicit = getattr(node, "is_dark_theme", None)
            if isinstance(explicit, bool):
                return explicit
            node_db = getattr(node, "db", None)
            if node_db is not None and isinstance(getattr(node_db, "cfg", None), dict):
                return str(node_db.cfg.get("theme", "light")).strip().lower() == "dark"
            node = node.parentWidget() if hasattr(node, "parentWidget") else None
        except RuntimeError:
            break
    app = QApplication.instance()
    if app is not None:
        candidates = []
        try:
            active_win = app.activeWindow()
            if _qt_is_valid(active_win):
                candidates.append(active_win)
        except RuntimeError:
            pass
        try:
            import sys as _sys
            main_mod = _sys.modules.get("main")
            active_main = getattr(main_mod, "_ACTIVE_MAIN_WINDOW", None) if main_mod is not None else None
            if _qt_is_valid(active_main) and active_main not in candidates:
                candidates.append(active_main)
        except RuntimeError:
            pass
        for w in candidates:
            try:
                if not _qt_is_valid(w) or not getattr(w, "isVisible", lambda: False)():
                    continue
                explicit = getattr(w, "is_dark_theme", None)
                if isinstance(explicit, bool):
                    return explicit
                w_db = getattr(w, "db", None)
                if w_db is not None and isinstance(getattr(w_db, "cfg", None), dict):
                    return str(w_db.cfg.get("theme", "light")).strip().lower() == "dark"
            except RuntimeError:
                continue
    try:
        from database import load_app_config
        cfg = load_app_config()
        if isinstance(cfg, dict) and "theme" in cfg:
            return str(cfg.get("theme", "light")).strip().lower() == "dark"
    except Exception:
        pass
    return bool(default)


def build_theme_palette(is_dark: bool) -> QPalette:
    """Construct an explicit Light/Dark QPalette so OS/global themes never bleed into popups."""
    pal = QPalette()
    if is_dark:
        pal.setColor(QPalette.Window, QColor("#0f172a"))
        pal.setColor(QPalette.WindowText, QColor("#f8fafc"))
        pal.setColor(QPalette.Base, QColor("#1e293b"))
        pal.setColor(QPalette.AlternateBase, QColor("#263449"))
        pal.setColor(QPalette.Text, QColor("#f8fafc"))
        pal.setColor(QPalette.Button, QColor("#334155"))
        pal.setColor(QPalette.ButtonText, QColor("#f8fafc"))
        pal.setColor(QPalette.Highlight, QColor("#1e3a5f"))
        pal.setColor(QPalette.HighlightedText, QColor("#f8fafc"))
    else:
        pal.setColor(QPalette.Window, QColor("#f8fafc"))
        pal.setColor(QPalette.WindowText, QColor("#0f172a"))
        pal.setColor(QPalette.Base, QColor("#ffffff"))
        pal.setColor(QPalette.AlternateBase, QColor("#f1f5f9"))
        pal.setColor(QPalette.Text, QColor("#0f172a"))
        pal.setColor(QPalette.Button, QColor("#e2e8f0"))
        pal.setColor(QPalette.ButtonText, QColor("#0f172a"))
        pal.setColor(QPalette.Highlight, QColor("#dbeafe"))
        pal.setColor(QPalette.HighlightedText, QColor("#0f172a"))
    return pal


def apply_dialog_theme(dialog, is_dark=None, *, parent=None, db=None, include_message_box: bool = True) -> bool:
    """Apply consistent RTL Light/Dark QPalette and QSS to any QDialog/QMessageBox popup."""
    if is_dark is None:
        is_dark = resolve_active_dark_theme(parent=parent or dialog, db=db)
    dark = bool(is_dark)
    if hasattr(dialog, "is_dark_theme"):
        dialog.is_dark_theme = dark
    dialog.setAttribute(Qt.WA_StyledBackground, True)
    dialog.setAutoFillBackground(True)
    dialog.setLayoutDirection(Qt.RightToLeft)
    dialog.setPalette(build_theme_palette(dark))

    if dark:
        bg = "#0f172a"
        panel = "#1e293b"
        fg = "#f8fafc"
        muted = "#cbd5e1"
        input_bg = "#1e293b"
        border = "#475569"
        hover = "#334155"
        sec_bg = "#334155"
        sec_fg = "#f8fafc"
        sec_border = "#64748b"
        sec_hover = "#475569"
    else:
        bg = "#f8fafc"
        panel = "#ffffff"
        fg = "#0f172a"
        muted = "#475569"
        input_bg = "#ffffff"
        border = "#cbd5e1"
        hover = "#e2e8f0"
        sec_bg = "#e2e8f0"
        sec_fg = "#0f172a"
        sec_border = "#94a3b8"
        sec_hover = "#cbd5e1"

    selector = "QDialog, QMessageBox" if include_message_box else "QDialog"
    qss = f"""
        {selector} {{
            background-color: {bg};
            color: {fg};
            font-family: 'Segoe UI', 'Tahoma', sans-serif;
        }}
        QLabel {{
            background: transparent;
            color: {fg};
        }}
        QLabel#settingsHint {{
            color: {muted};
            font-size: 11px;
        }}
        QGroupBox {{
            background-color: {panel};
            color: {fg};
            border: 1px solid {border};
            border-radius: 8px;
            margin-top: 12px;
            padding-top: 14px;
            font-weight: bold;
        }}
        QGroupBox::title {{
            subcontrol-origin: margin;
            subcontrol-position: top right;
            right: 12px;
            padding: 0 8px;
            color: {muted};
        }}
        QLineEdit, QPlainTextEdit, QComboBox, QSpinBox {{
            background-color: {input_bg};
            color: {fg};
            border: 1px solid {border};
            border-radius: 6px;
            padding: 6px 8px;
            min-height: 24px;
        }}
        QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus {{
            border: 1.5px solid #3b82f6;
        }}
        QComboBox QAbstractItemView, QListWidget, QScrollArea, QWidget#scrollContent {{
            background-color: {input_bg};
            color: {fg};
            border: 1px solid {border};
        }}
        QComboBox QAbstractItemView::item:hover, QListWidget::item:hover {{
            background-color: {hover};
            color: {fg};
        }}
        QComboBox QAbstractItemView::item:selected, QListWidget::item:selected {{
            background-color: {"#1e3a5f" if dark else "#dbeafe"};
            color: {"#f8fafc" if dark else "#0f172a"};
        }}
        QTableWidget::item:selected, QTableWidget::item:selected:active, QTableWidget::item:selected:!active {{
            background-color: {"#1e3a5f" if dark else "#dbeafe"};
            color: {"#f8fafc" if dark else "#0f172a"};
        }}
        QCheckBox, QRadioButton {{
            background: transparent;
            color: {fg};
            spacing: 8px;
            font-weight: bold;
        }}
        QCheckBox::indicator, QRadioButton::indicator {{
            width: 17px;
            height: 17px;
            border: 1.5px solid {sec_border};
            background-color: {input_bg};
            border-radius: 4px;
        }}
        QRadioButton::indicator {{
            border-radius: 9px;
        }}
        QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
            background-color: #2563eb;
            border: 1.5px solid #1d4ed8;
        }}
        QPushButton {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(5,150,105,0.90), stop:1 rgba(4,120,87,0.96));
            color: #ffffff;
            border: 1px solid rgba(52,211,153,0.45);
            border-radius: 6px;
            padding: 7px 16px;
            font-weight: bold;
            min-height: 26px;
        }}
        QPushButton:hover {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(16,185,129,0.95), stop:1 rgba(5,150,105,1.0));
        }}
        QPushButton:focus {{
            border: 1.5px solid #6ee7b7;
        }}
        QPushButton:disabled,
        QPushButton#btnSuccess:disabled,
        QPushButton#btnEdit:disabled,
        QPushButton#btnCart:disabled,
        QPushButton#btnDanger:disabled,
        QPushButton#btnSecondary:disabled {{
            background: {sec_bg};
            color: {muted};
            border: 1px solid {border};
        }}
        QPushButton#btnSuccess {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(5,150,105,0.90), stop:1 rgba(4,120,87,0.96));
            color: #ffffff;
            border: 1px solid rgba(52,211,153,0.45);
        }}
        QPushButton#btnSuccess:hover {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(16,185,129,0.95), stop:1 rgba(5,150,105,1.0));
        }}
        QPushButton#btnEdit {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(37,99,235,0.90), stop:1 rgba(29,78,216,0.96));
            color: #ffffff;
            border: 1px solid rgba(96,165,250,0.48);
        }}
        QPushButton#btnEdit:hover {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(59,130,246,0.95), stop:1 rgba(37,99,235,1.0));
        }}
        QPushButton#btnCart {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(234,88,12,0.92), stop:1 rgba(194,65,12,0.97));
            color: #ffffff;
            border: 1px solid rgba(251,146,60,0.50);
        }}
        QPushButton#btnCart:hover {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(249,115,22,0.96), stop:1 rgba(234,88,12,1.0));
        }}
        QPushButton#btnDanger {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(220,38,38,0.90), stop:1 rgba(185,28,28,0.97));
            color: #ffffff;
            border: 1px solid rgba(248,113,113,0.45);
        }}
        QPushButton#btnDanger:hover {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(239,68,68,0.96), stop:1 rgba(220,38,38,1.0));
        }}
        QPushButton#btnSecondary {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {sec_bg}, stop:1 {hover});
            color: {sec_fg};
            border: 1px solid {sec_border};
        }}
        QPushButton#btnSecondary:hover {{
            background: {sec_hover};
        }}
    """
    dialog.setStyleSheet(qss)
    st = dialog.style()
    if st is not None:
        for w in [dialog] + dialog.findChildren(QWidget):
            try:
                st.unpolish(w)
                st.polish(w)
                w.update()
            except Exception:
                pass
    return dark

PERSIAN_ARABIC_MAP = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

_LTR_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z0-9._/+%-]*:|[A-Za-z][A-Za-z0-9._/+%-]*|\d+(?:[.,]\d+)?(?:[A-Za-z]+|%))"
)
_BIDI_CONTROL_RE = re.compile(r"[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")


def bidi_isolate_text(value) -> str:
    """Return clean logical text. Widgets choose paragraph direction; data stays unmarked."""
    text = "" if value is None else str(value)
    return _BIDI_CONTROL_RE.sub("", text).translate(
        dict.fromkeys(map(ord, "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"))
    )


def strip_bidi_controls(value) -> str:
    """Remove invisible directional controls before searching or parsing visible UI text."""
    return _BIDI_CONTROL_RE.sub("", "" if value is None else str(value))


def mixed_bidi_tooltip(value) -> str:
    """Render mixed Persian/English tooltip lines with explicit paragraph direction."""
    rendered = []
    for line in str(value or "").splitlines():
        direction = "ltr" if re.search(r"[A-Za-z]", line) else "rtl"
        alignment = "left" if direction == "ltr" else "right"
        rendered.append(
            f'<div dir="{direction}" align="{alignment}" '
            f'style="direction:{direction}; text-align:{alignment}; '
            f'width:100%; white-space:pre-wrap;">'
            f'{html.escape(line)}</div>'
        )
    return (
        '<html dir="rtl"><body dir="rtl" align="right" '
        'style="direction:rtl; text-align:right; width:100%; '
        'margin:0; padding:4px;">'
        + "".join(rendered)
        + "</body></html>"
    )


def normalize_catalog_label(value) -> str:
    """Canonical comparison key for Persian labels with optional spaces/ZWNJ."""
    text = "" if value is None else str(value)
    text = text.replace("\u064a", "\u06cc").replace("\u0643", "\u06a9")
    text = text.replace("\u200c", "").replace("\u200d", "").replace("\ufeff", "")
    return re.sub(r"\s+", "", text).casefold()


def _unique_catalog_labels(values):
    """Deduplicate labels by their normalized Persian/Latin spelling."""
    result = []
    seen = set()
    for value in values or []:
        label = str(value).strip()
        key = normalize_catalog_label(label)
        if label and key and key not in seen:
            seen.add(key)
            result.append(label)
    return result

# Taxonomy constants are dynamically populated from external seed or database config; no hardcoded taxonomy in source.
MAIN_CATEGORIES = []
DEFAULT_SUBCATEGORIES = {}
CPU_LIST = []
RAM_CAPACITIES = []
STORAGE_LIST = []
GPU_LIST = []
DEFAULT_COLORS = []
DEFAULT_ATTRIBUTES = {}


def normalize_digits(text: str) -> str:
    if not text:
        return ""
    return str(text).translate(PERSIAN_ARABIC_MAP)


def auto_capitalize_first_char(text: str) -> str:
    """Uppercase ONLY the first Latin letter if lowercased, leaving all remaining characters untouched (REQ-1).
    Does NOT use str.capitalize() to avoid destroying mixed-case hardware strings (e.g. DDR4, NVMe, Core i7, RTX 4060).
    """
    if not text:
        return ""
    text = normalize_digits(text)
    for i, ch in enumerate(text):
        if ch.isspace():
            continue
        if ch.islower():
            return text[:i] + ch.upper() + text[i + 1:]
        break
    return text


def auto_capitalize_english(text: str) -> str:
    """تبدیل تمامی حروف انگلیسی به حروف بزرگ (UPPERCASE) ویژه برند و مدل کالا"""
    if not text:
        return ""
    return normalize_digits(text).upper()


from utils.datetime_format import (
    CALENDAR_GREGORIAN,
    CALENDAR_HIJRI,
    CALENDAR_JALALI,
    CALENDAR_LOOKUP,
    CALENDAR_YEAR_BOUNDS,
    DEFAULT_TIMEZONE,
    HIJRI_METHOD_TABULAR_EXTRAPOLATED,
    add_calendar_days,
    convert_date,
    detect_date_calendar,
    format_date_for_display,
    from_gregorian_date,
    get_calendar_month_days,
    get_hijri_conversion_method,
    get_today_date,
    parse_date_to_gregorian,
    parse_utc_instant,
    to_gregorian_date,
)

def add_jalali_months(start_date_str: str, months: int) -> str:
    try:
        parts = [int(x) for x in normalize_digits(start_date_str).split("/")]
        y, m, d = parts[0], parts[1], parts[2]
        total_m = (m - 1) + int(months)
        ny = y + (total_m // 12)
        nm = (total_m % 12) + 1
        max_d = get_calendar_month_days(ny, nm, detect_date_calendar(start_date_str))
        nd = min(d, max_d)
        return f"{ny:04d}/{nm:02d}/{nd:02d}"
    except Exception:
        return start_date_str


def add_jalali_days(start_date_str: str, days: int, cal_type: str | None = None) -> str:
    """Add exact calendar days respecting the active/detected calendar."""
    try:
        cal = cal_type or detect_date_calendar(start_date_str)
        res = add_calendar_days(start_date_str, int(days), cal)
        return res or start_date_str
    except Exception:
        return start_date_str




def _animate_scrollbar(owner, scrollbar, amount):
    """Accumulate successive wheel ticks against the pending animation target."""
    if not _qt_is_valid(owner) or not _qt_is_valid(scrollbar):
        return False
    if not amount or scrollbar.maximum() <= scrollbar.minimum():
        return False

    animation = getattr(owner, "_wheel_animation", None)
    base_value = scrollbar.value()
    if _qt_is_valid(animation) and animation.state() == QAbstractAnimation.Running:
        try:
            base_value = int(animation.endValue())
        except (TypeError, ValueError):
            base_value = scrollbar.value()

    target = max(
        scrollbar.minimum(),
        min(scrollbar.maximum(), base_value - int(amount)),
    )
    if target == scrollbar.value():
        if _qt_is_valid(animation) and animation.state() == QAbstractAnimation.Running:
            animation.stop()
        return True

    if _qt_is_valid(animation):
        animation.stop()
        animation.deleteLater()
    owner._wheel_animation = None

    animation = QPropertyAnimation(scrollbar, b"value", owner)
    animation.setDuration(180)
    animation.setEasingCurve(QEasingCurve.OutCubic)
    animation.setStartValue(scrollbar.value())
    animation.setEndValue(target)

    def release_animation():
        if _qt_is_valid(owner) and getattr(owner, "_wheel_animation", None) is animation:
            owner._wheel_animation = None
        if _qt_is_valid(animation):
            animation.deleteLater()

    animation.finished.connect(release_animation)
    owner._wheel_animation = animation
    animation.start()
    return True


def _wheel_amount(event, horizontal=False):
    """Normalize mouse-wheel and touchpad deltas to pixel-like scroll steps."""
    pixel_delta = event.pixelDelta()
    angle_delta = event.angleDelta()
    if horizontal:
        amount = pixel_delta.x() or pixel_delta.y() or angle_delta.x() or angle_delta.y()
    else:
        amount = pixel_delta.y() or pixel_delta.x() or angle_delta.y() or angle_delta.x()
        if not pixel_delta.y() and not pixel_delta.x():
            amount = int(amount)
    return int(amount)


class SmoothScrollArea(QScrollArea):
    """A pixel-based scroll area with accumulated, eased mouse-wheel animation."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._wheel_animation = None

    def wheelEvent(self, event):
        horizontal = bool(event.modifiers() & Qt.ShiftModifier)
        scrollbar = (
            self.horizontalScrollBar() if horizontal else self.verticalScrollBar()
        )
        amount = _wheel_amount(event, horizontal=horizontal)
        if not amount or scrollbar.maximum() <= scrollbar.minimum():
            return super().wheelEvent(event)
        if _animate_scrollbar(self, scrollbar, amount):
            event.accept()
        else:
            super().wheelEvent(event)


class SmoothScrollTableWidget(QTableWidget):
    """Table widget with smooth pixel scrolling, including when the cursor is over a table."""

    def __init__(self, rows=0, columns=0, parent=None):
        super().__init__(rows, columns, parent)
        self._wheel_animation = None

    def wheelEvent(self, event):
        horizontal = bool(event.modifiers() & Qt.ShiftModifier)
        scrollbar = (
            self.horizontalScrollBar() if horizontal else self.verticalScrollBar()
        )
        amount = _wheel_amount(event, horizontal=horizontal)
        if not amount or scrollbar.maximum() <= scrollbar.minimum():
            return super().wheelEvent(event)
        if _animate_scrollbar(self, scrollbar, amount):
            event.accept()
        else:
            super().wheelEvent(event)


class SmoothScrollListWidget(QListWidget):
    """List widget with the same eased wheel scrolling as pages and tables."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._wheel_animation = None
        self.enable_row_toggle = False
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(18)

    def mousePressEvent(self, event):
        if getattr(self, "enable_row_toggle", False) and event.button() == Qt.LeftButton:
            pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
            item = self.itemAt(pos)
            if item is not None and (item.flags() & Qt.ItemIsUserCheckable):
                new_state = Qt.Unchecked if item.checkState() == Qt.Checked else Qt.Checked
                item.setCheckState(new_state)
                self.setCurrentItem(item)
                event.accept()
                return
        super().mousePressEvent(event)

    def wheelEvent(self, event):
        amount = _wheel_amount(event, horizontal=False)
        scrollbar = self.verticalScrollBar()
        if not amount or scrollbar.maximum() <= scrollbar.minimum():
            return super().wheelEvent(event)
        if _animate_scrollbar(self, scrollbar, amount):
            event.accept()
        else:
            super().wheelEvent(event)


class CollapsibleSection(QWidget):
    """Compact, keyboard-accessible section whose content is collapsed by default."""

    def __init__(self, title: str, content: QWidget, parent=None):
        super().__init__(parent)
        self.content = content
        self.header = QPushButton(f"▸  {title}")
        self.header.setObjectName("collapsibleSectionHeader")
        self._expanded = False
        self.header.setMinimumHeight(38)
        self.content.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        layout.addWidget(self.header)
        layout.addWidget(self.content)
        # Use pressed(), which has no Python bool payload. Expansion state is kept
        # in this widget instead of relying on QPushButton's checkable state.
        self.header.pressed.connect(self._on_header_pressed)

    def _on_header_pressed(self):
        self._expanded = not self._expanded
        title = self.header.text().lstrip("▸▾ ").strip()
        if self._expanded:
            self.content.show()
            self.header.setText("▾  " + title)
        else:
            self.content.hide()
            self.header.setText("▸  " + title)

    def collapse(self):
        if self._expanded:
            self._expanded = False
            title = self.header.text().lstrip("▸▾ ").strip()
            self.content.hide()
            self.header.setText("▸  " + title)

    def expand(self):
        if not self._expanded:
            self._expanded = True
            title = self.header.text().lstrip("▸▾ ").strip()
            self.content.show()
            self.header.setText("▾  " + title)

    def is_expanded(self) -> bool:
        return self._expanded


class SmartLineEdit(QLineEdit):
    """فیلد متنی هوشمند با تبدیل اعداد به انگلیسی و بزرگ‌نویسی خودکار حرف اول (یا تمام حروف برای برند و مدل)."""

    def __init__(self, placeholder="", parent=None, all_caps=False, preserve_persian_digits=False):
        super().__init__(parent)
        self.all_caps = bool(all_caps)
        self.preserve_persian_digits = bool(preserve_persian_digits)
        if placeholder:
            self.setPlaceholderText(placeholder)
        self.textEdited.connect(self._on_text_edited)

    def _transform_text(self, txt: str) -> str:
        if not txt:
            return ""
        if self.preserve_persian_digits:
            for i, ch in enumerate(txt):
                if ch.isspace():
                    continue
                if ch.islower():
                    return txt[:i] + ch.upper() + txt[i + 1:]
                break
            return txt
        if self.all_caps:
            return auto_capitalize_english(txt)
        return auto_capitalize_first_char(txt)


    def _on_text_edited(self, txt):
        new_txt = self._transform_text(txt)
        if new_txt != txt:
            pos = self.cursorPosition()
            has_sel = self.hasSelectedText()
            sel_start = self.selectionStart()
            sel_len = self.selectionLength()
            self.blockSignals(True)
            super().setText(new_txt)
            if has_sel and sel_start >= 0 and sel_len > 0:
                self.setSelection(sel_start, sel_len)
            else:
                self.setCursorPosition(pos)
            self.blockSignals(False)

    def setText(self, txt: str):
        super().setText(self._transform_text(str(txt or "")))

    def text(self) -> str:
        return self._transform_text(super().text())


class WarrantyLineEdit(SmartLineEdit):
    """فیلد ویرایش مدت گارانتی با انتخاب هوشمند صرفاً بخش عددی هنگام کلیک یا فوکوس."""

    _DIGITS_PREFIX_RE = re.compile(r"^\s*([0-9\u06f0-\u06f9]+)")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._had_focus_on_press = False
        self._digits_selected_on_press = False
        self._press_pos = None
        self.installEventFilter(self)

    def _digits_span(self):
        match = self._DIGITS_PREFIX_RE.match(self.text())
        if not match:
            return None
        return match.start(1), match.end(1) - match.start(1)

    def eventFilter(self, watched, event):
        if watched is self:
            etype = event.type()
            if etype == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                self._had_focus_on_press = self.hasFocus()
                span = self._digits_span()
                self._digits_selected_on_press = bool(
                    span is not None
                    and self.hasSelectedText()
                    and self.selectionStart() == span[0]
                    and len(self.selectedText()) == span[1]
                )
                self._press_pos = (
                    event.position().toPoint() if hasattr(event, "position") else event.pos()
                )
            elif etype == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
                release_pos = (
                    event.position().toPoint() if hasattr(event, "position") else event.pos()
                )
                dragged = False
                if self._press_pos is not None:
                    dragged = (release_pos - self._press_pos).manhattanLength() > 4
                self._press_pos = None
                # Ignore drags or an already-active selection so manual cursor edits still work.
                if not dragged and not self.hasSelectedText() and not (
                    self._had_focus_on_press and self._digits_selected_on_press
                ):
                    self._schedule_select_digits_only()
        return super().eventFilter(watched, event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if event.reason() != Qt.MouseFocusReason:
            self._schedule_select_digits_only()

    def _schedule_select_digits_only(self):
        QTimer.singleShot(0, self, self._select_digits_only)

    def _select_digits_only(self):
        span = self._digits_span()
        if span is not None:
            self.setSelection(span[0], span[1])


class PriceInput(QLineEdit):
    """فیلد قیمت بر حسب تومان با جداکننده هزارگان و افزودن خودکار صفر طبق تنظیمات"""

    # object keeps Python's full 64-bit integer value; Qt's C++ int signal is 32-bit.
    valueChanged = Signal(object)

    def __init__(self, db_manager, parent=None):
        super().__init__(parent)
        self.db = db_manager
        self._raw_typed = False
        self._had_prefilled = False
        self._last_clean_len = 0
        self.setPlaceholderText("مبلغ (تومان)")
        zero_count = int(self.db.cfg.get("zero_append_count", 3) or 0)
        self.setToolTip(
            "مبلغ را به تومان وارد کنید (بدون صفر اضافی)"
            if zero_count <= 0 else
            f"مبلغ را به تومان وارد کنید ({zero_count} صفر به‌صورت خودکار اضافه می‌شود)"
        )
        self.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.textEdited.connect(self._on_edited)
        self.editingFinished.connect(self._apply_auto_zeros)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if event.reason() != Qt.MouseFocusReason:
            self.selectAll()

    def mousePressEvent(self, event):
        super().mousePressEvent(event)

    def _on_edited(self, txt):
        raw_txt = str(txt or "")
        has_comma = ("," in raw_txt) or ("٬" in raw_txt)
        cursor_pos = self.cursorPosition()
        digits_before = sum(1 for ch in normalize_digits(raw_txt[:cursor_pos]) if ch.isdigit())
        clean = "".join(ch for ch in normalize_digits(raw_txt) if ch.isdigit())
        delta_len = len(clean) - self._last_clean_len
        self._last_clean_len = len(clean)

        # Apply auto-zeros ONLY on fresh shorthand digit typing from empty/0/full replacement,
        # never when editing/pasting an already-formatted multi-thousand value.
        if not clean or clean == "0":
            self._had_prefilled = False
            self._raw_typed = False
        elif has_comma and (self._had_prefilled or delta_len > 1):
            self._raw_typed = False
        elif self._had_prefilled and has_comma:
            self._raw_typed = False
        else:
            if not has_comma and self._had_prefilled and delta_len <= 0:
                # Full-selection replacement typed over an existing formatted value (e.g., "5" over "1,500,000").
                self._had_prefilled = False
            self._raw_typed = True

        was_blocked = self.signalsBlocked()
        self.blockSignals(True)
        if clean:
            formatted = f"{int(clean):,}"
            self.setText(formatted)
            new_pos = 0
            seen_digits = 0
            for idx_c, ch in enumerate(formatted):
                if seen_digits >= digits_before:
                    break
                if ch.isdigit():
                    seen_digits += 1
                new_pos = idx_c + 1
            self.setCursorPosition(new_pos)
        else:
            self.setText("")
        self.blockSignals(was_blocked)
        if not was_blocked:
            self.valueChanged.emit(self.get_value())

    def _apply_auto_zeros(self):
        if not self._raw_typed:
            return
        self._raw_typed = False
        zeros = max(0, int(self.db.cfg.get("zero_append_count", 3) or 0))
        val = self.get_value()
        if zeros > 0 and val > 0:
            val = val * (10**zeros)
            self._had_prefilled = True
            self._last_clean_len = len(str(val))
            was_blocked = self.signalsBlocked()
            self.blockSignals(True)
            self.setText(f"{val:,}")
            self.blockSignals(was_blocked)
            self.setToolTip(f"{val:,} تومان")
            if not was_blocked:
                self.valueChanged.emit(val)
        elif val > 0:
            self._had_prefilled = True

    def get_value(self) -> int:
        clean = "".join(ch for ch in normalize_digits(self.text()) if ch.isdigit())
        return int(clean) if clean else 0

    def set_value(self, amount: int):
        self._raw_typed = False
        val = int(amount) if amount else 0
        self._had_prefilled = bool(val > 0)
        self._last_clean_len = len(str(val)) if val > 0 else 0
        was_blocked = self.signalsBlocked()
        self.blockSignals(True)
        self.setText(f"{val:,}" if val else "0")
        self.blockSignals(was_blocked)
        self.setToolTip(f"{val:,} تومان" if val else "0 تومان")
        if not was_blocked:
            self.valueChanged.emit(val)


class VarianceClassificationControl(QWidget):
    """Conditional variance selector shown ONLY when entered != reference (§4.1 & §4.2)."""

    classificationChanged = Signal(str)

    def __init__(
        self,
        db=None,
        *,
        context: str = pricing_domain.CONTEXT_CUSTOMER,
        scope: str = "unit",
        is_settlement_field: bool = False,
        default_below: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self.db = db
        self._context = pricing_domain.normalize_pricing_context(context)
        self._scope = scope
        self._is_settlement_field = bool(is_settlement_field)
        self._default_below = str(default_below or "")
        self._entered = 0
        self._reference = 0
        self._qty = 1
        self._selected_choice = ""
        self._last_result: pricing_domain.VarianceClassification | None = None

        self.setLayoutDirection(Qt.RightToLeft)
        hl = QHBoxLayout(self)
        hl.setContentsMargins(0, 2, 0, 2)
        hl.setSpacing(6)

        self.lbl_title = QLabel("تفاوت با مرجع:")
        self.cb_choice = QComboBox()
        self.cb_choice.setLayoutDirection(Qt.RightToLeft)
        self.cb_choice.setMinimumWidth(120)
        self.cb_choice.currentIndexChanged.connect(self._on_user_selected)

        self.lbl_badge = QLabel("")
        self.lbl_badge.setAlignment(Qt.AlignCenter)
        self.lbl_badge.setWordWrap(False)

        hl.addWidget(self.lbl_title)
        hl.addWidget(self.cb_choice)
        hl.addWidget(self.lbl_badge, 1)
        self.setVisible(False)

    def _on_user_selected(self, *_):
        self._selected_choice = str(self.cb_choice.currentData() or self.cb_choice.currentText() or "").strip()
        self._recompute_and_render()
        if self._last_result is not None and self._last_result.is_control_visible:
            self.classificationChanged.emit(self._last_result.selected_classification)

    def set_context(self, context: str):
        self._context = pricing_domain.normalize_pricing_context(context)
        self._recompute_and_render()

    def set_choice(self, choice: str):
        self._selected_choice = str(choice or "").strip()
        self._recompute_and_render()

    def current_choice(self) -> str:
        if self._last_result is not None and self._last_result.is_control_visible:
            return self._last_result.selected_classification
        return ""

    def current_result(self) -> pricing_domain.VarianceClassification | None:
        return self._last_result

    def set_comparison(
        self,
        entered: int,
        reference: int,
        *,
        qty: int = 1,
        context: str | None = None,
        scope: str | None = None,
        default_below: str | None = None,
    ) -> pricing_domain.VarianceClassification:
        self._entered = max(0, int(entered or 0))
        self._reference = max(0, int(reference or 0))
        self._qty = max(1, int(qty or 1))
        if context is not None:
            self._context = pricing_domain.normalize_pricing_context(context)
        if scope is not None:
            self._scope = scope
        if default_below is not None:
            self._default_below = str(default_below or "")
        return self._recompute_and_render()

    def _recompute_and_render(self) -> pricing_domain.VarianceClassification:
        dark_mode = resolve_active_dark_theme(parent=self, db=self.db)
        vc = pricing_domain.classify_variance(
            self._entered,
            self._reference,
            selected_choice=self._selected_choice,
            context=self._context,
            scope=self._scope,
            qty=self._qty,
            is_settlement_field=self._is_settlement_field,
            dark_mode=dark_mode,
            default_below=self._default_below,
        )
        self._last_result = vc
        if not vc.is_control_visible:
            self.setVisible(False)
            self.lbl_badge.setText("")
            return vc

        self._selected_choice = vc.selected_classification
        want_opts = list(vc.options)
        cur_opts = [self.cb_choice.itemData(i) for i in range(self.cb_choice.count())]
        was_blocked = self.cb_choice.signalsBlocked()
        self.cb_choice.blockSignals(True)
        if cur_opts != want_opts:
            self.cb_choice.clear()
            for opt in want_opts:
                self.cb_choice.addItem(opt, opt)
        idx = self.cb_choice.findData(vc.selected_classification)
        if idx >= 0 and self.cb_choice.currentIndex() != idx:
            self.cb_choice.setCurrentIndex(idx)
        self.cb_choice.blockSignals(was_blocked)

        abs_diff = abs(vc.aggregate_diff)
        badge_txt = f"{vc.direction_label}: {abs_diff:,} ت"
        self.lbl_badge.setText(badge_txt)
        spec = vc.color_spec
        if spec:
            self.lbl_badge.setStyleSheet(
                f"font-weight: bold; padding: 3px 8px; border-radius: 5px; "
                f"color: {spec['fg']}; background-color: {spec['bg']}; border: 1px solid {spec['border']};"
            )
        else:
            self.lbl_badge.setStyleSheet("font-weight: bold; padding: 3px 8px;")
        self.setToolTip(
            f"مبلغ واردشده: {vc.entered:,} ت | مبلغ مرجع: {vc.reference:,} ت | "
            f"تعداد: {vc.qty} | نتیجه: {vc.direction_label} ({abs_diff:,} ت)"
        )
        self.setVisible(True)
        return vc


class _ComboSearchProxyModel(QSortFilterProxyModel):
    """Filter combo suggestions using visible text plus an optional hidden search field."""

    def __init__(self, search_role, parent=None):
        super().__init__(parent)
        self.search_role = search_role
        self.query = ""
        self.setFilterCaseSensitivity(Qt.CaseInsensitive)

    def refresh_filter(self):
        """Re-evaluate proxy filter without deprecated invalidateFilter() warnings."""
        if hasattr(self, "beginFilterChange") and hasattr(self, "endFilterChange"):
            self.beginFilterChange()
            self.endFilterChange()
        else:
            self.invalidateFilter()

    def set_query(self, query):
        self.query = auto_capitalize_first_char(query).strip()
        self.refresh_filter()

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        if not self.query:
            return True
        source = self.sourceModel()
        index = source.index(source_row, self.filterKeyColumn(), source_parent)
        visible = source.data(index, Qt.DisplayRole) or ""
        searchable = source.data(index, self.search_role) or ""
        q = self.query.casefold().strip()
        haystack = f"{visible} {searchable}".casefold()
        return q in haystack or auto_capitalize_first_char(self.query) in auto_capitalize_first_char(f"{visible} {searchable}")


class SearchableComboBox(QComboBox):
    """Editable combo with completion against visible labels and hidden search keywords."""

    SEARCH_ROLE = Qt.UserRole + 37
    EXACT_CODE_ROLE = Qt.UserRole + 38

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.NoInsert)
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(10)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        # Keep the logical order of mixed Persian/Latin selectors in the collapsed view.
        self.lineEdit().setLayoutDirection(Qt.LeftToRight)
        self.lineEdit().setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self._exact_enter_enabled = False
        self._search_proxy = _ComboSearchProxyModel(self.SEARCH_ROLE, self)
        self._search_proxy.setSourceModel(self.model())
        completer = QCompleter(self._search_proxy, self)
        # Proxy model is the sole filter source; Qt must not apply a second visible-text filter.
        completer.setCompletionMode(QCompleter.UnfilteredPopupCompletion)
        completer.setCompletionColumn(0)
        completer.setCompletionRole(Qt.DisplayRole)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.setCompleter(completer)
        completer.activated[QModelIndex].connect(self._on_completer_index_activated)
        self.lineEdit().textEdited.connect(self._normalize_search)
        self.currentTextChanged.connect(lambda t: self.setToolTip(t))

    def _on_completer_index_activated(self, proxy_index: QModelIndex):
        src_idx = self._search_proxy.mapToSource(proxy_index)
        if src_idx.isValid():
            row = src_idx.row()
            self.setCurrentIndex(row)
            self.activated.emit(row)

    def set_exact_enter_selection(self, enabled: bool = True):
        """Enable exact normalized-digit Enter/Return item selection without form submission."""
        self._exact_enter_enabled = bool(enabled)
        if self._exact_enter_enabled and self.lineEdit() is not None:
            self.lineEdit().installEventFilter(self)
            self.installEventFilter(self)

    def setItemExactCode(self, index: int, code: str):
        if 0 <= index < self.count():
            norm = normalize_digits(str(code or "")).strip()
            self.setItemData(index, norm, self.EXACT_CODE_ROLE)

    def _find_exact_code_index(self, raw_query: str) -> int:
        query = normalize_digits(str(raw_query or "")).strip().casefold()
        if not query:
            return -1
        for idx in range(self.count()):
            stored_code = normalize_digits(str(self.itemData(idx, self.EXACT_CODE_ROLE) or "")).strip().casefold()
            if stored_code and stored_code == query:
                return idx
            data = self.itemData(idx)
            if isinstance(data, dict):
                for key in ("code", "batch_code", "p_code", "serial_number"):
                    cand = normalize_digits(str(data.get(key) or "")).strip().casefold()
                    if cand and cand == query:
                        return idx
            vis = normalize_digits(strip_bidi_controls(self.itemText(idx))).strip().casefold()
            if vis == query:
                return idx
            if "|" in vis:
                head = vis.split("|", 1)[0].strip()
                if head == query:
                    return idx
        return -1

    def eventFilter(self, watched, event):
        if (
            self._exact_enter_enabled
            and event is not None
            and event.type() == QEvent.KeyPress
            and watched in (self, self.lineEdit())
            and event.key() in (Qt.Key_Return, Qt.Key_Enter)
        ):
            raw_txt = self.lineEdit().text() if self.lineEdit() is not None else super().currentText()
            matched_idx = self._find_exact_code_index(raw_txt)
            if self.completer() and self.completer().popup():
                self.completer().popup().hide()
            if matched_idx >= 0:
                if self.currentIndex() == matched_idx:
                    self.setCurrentIndex(-1)
                self.setCurrentIndex(matched_idx)
                self.activated.emit(matched_idx)
            return True
        return super().eventFilter(watched, event)

    def setItemSearchText(self, index: int, search_text: str):
        if 0 <= index < self.count():
            self.setItemData(index, str(search_text or ""), self.SEARCH_ROLE)
            self._search_proxy.refresh_filter()

    def _normalize_search(self, txt):
        norm = auto_capitalize_first_char(txt)
        self._search_proxy.set_query(norm)
        if norm != txt:
            pos = self.lineEdit().cursorPosition()
            self.lineEdit().blockSignals(True)
            self.lineEdit().setText(norm)
            self.lineEdit().setCursorPosition(pos)
            self.lineEdit().blockSignals(False)
        return norm

    def currentText(self) -> str:
        return auto_capitalize_first_char(super().currentText())


class QuantitySelector(QComboBox):
    qtyChanged = Signal(int)

    def __init__(self, max_qty=100, parent=None):
        super().__init__(parent)
        self.setEditable(True)
        self.set_max_qty(max_qty)
        self.currentTextChanged.connect(self._on_change)

    def set_max_qty(self, max_qty: int):
        current = self.get_qty()
        self.blockSignals(True)
        self.clear()
        limit = max(1, min(int(max_qty), 300))
        for i in range(1, limit + 1):
            self.addItem(str(i), i)
        if 1 <= current <= max_qty:
            self.setCurrentText(str(current))
        else:
            self.setCurrentText("1")
        self.blockSignals(False)

    def _on_change(self, txt):
        clean = "".join(ch for ch in normalize_digits(txt) if ch.isdigit())
        if clean == "0":
            clean = "1"
        if clean != txt and clean:
            was_blocked = self.signalsBlocked()
            self.blockSignals(True)
            self.setCurrentText(clean)
            self.blockSignals(was_blocked)
        self.qtyChanged.emit(self.get_qty())

    def get_qty(self) -> int:
        clean = "".join(
            ch for ch in normalize_digits(self.currentText()) if ch.isdigit()
        )
        return max(1, int(clean)) if clean else 1


_CALENDAR_TITLES = {
    CALENDAR_JALALI: "انتخاب تاریخ شمسی",
    CALENDAR_HIJRI: "انتخاب تاریخ قمری",
    CALENDAR_GREGORIAN: "انتخاب تاریخ میلادی",
}

_CALENDAR_YEAR_BOUNDS = CALENDAR_YEAR_BOUNDS


def _default_bounds_for(cal_format: str) -> tuple[int, int]:
    return _CALENDAR_YEAR_BOUNDS.get(cal_format, _CALENDAR_YEAR_BOUNDS[CALENDAR_JALALI])

_CALENDAR_MONTHS = {
    CALENDAR_JALALI: [
        "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
        "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند",
    ],
    CALENDAR_HIJRI: [
        "محرم", "صفر", "ربیع‌الاول", "ربیع‌الثانی", "جمادی‌الاول", "جمادی‌الثانی",
        "رجب", "شعبان", "رمضان", "شوال", "ذیقعده", "ذیحجه",
    ],
    CALENDAR_GREGORIAN: [
        "ژانویه (Jan)", "فوریه (Feb)", "مارس (Mar)", "آوریل (Apr)",
        "مه (May)", "ژوئن (Jun)", "ژوئیه (Jul)", "اوت (Aug)",
        "سپتامبر (Sep)", "اکتبر (Oct)", "نوامبر (Nov)", "دسامبر (Dec)",
    ],
}


def _resolve_ancestor_calendar(widget, explicit_cal=None, _visited=None) -> str:
    if explicit_cal:
        return CALENDAR_LOOKUP.get(explicit_cal, CALENDAR_JALALI)
    visited = _visited if _visited is not None else set()
    ancestor = widget
    while ancestor is not None:
        obj_id = id(ancestor)
        if obj_id in visited:
            break
        visited.add(obj_id)
        if hasattr(ancestor, "get_active_calendar"):
            try:
                return CALENDAR_LOOKUP.get(ancestor.get_active_calendar(), CALENDAR_JALALI)
            except (AttributeError, RuntimeError, TypeError, ValueError):
                pass
        explicit_attr = getattr(ancestor, "_explicit_calendar_format", None)
        if explicit_attr:
            return CALENDAR_LOOKUP.get(explicit_attr, CALENDAR_JALALI)
        if not isinstance(ancestor, JalaliDateEdit) and hasattr(ancestor, "get_calendar_format"):
            try:
                return CALENDAR_LOOKUP.get(ancestor.get_calendar_format(), CALENDAR_JALALI)
            except (AttributeError, RuntimeError, TypeError, ValueError):
                pass
        if hasattr(ancestor, "db") and getattr(ancestor, "db", None) is not None:
            try:
                return CALENDAR_LOOKUP.get(
                    ancestor.db.get_setting("calendar_format", CALENDAR_JALALI),
                    CALENDAR_JALALI,
                )
            except (AttributeError, RuntimeError, TypeError, ValueError):
                pass
        ancestor = ancestor.parentWidget() if hasattr(ancestor, "parentWidget") else None
    return CALENDAR_JALALI


def _resolve_ancestor_timezone(widget, _visited=None) -> str:
    visited = _visited if _visited is not None else set()
    ancestor = widget
    while ancestor is not None:
        obj_id = id(ancestor)
        if obj_id in visited:
            break
        visited.add(obj_id)
        if hasattr(ancestor, "get_active_timezone"):
            try:
                return str(ancestor.get_active_timezone() or "Asia/Tehran")
            except (AttributeError, RuntimeError, TypeError, ValueError):
                pass
        if hasattr(ancestor, "db") and getattr(ancestor, "db", None) is not None:
            try:
                return str(ancestor.db.get_setting("display_timezone", "Asia/Tehran") or "Asia/Tehran")
            except (AttributeError, RuntimeError, TypeError, ValueError):
                pass
        ancestor = ancestor.parentWidget() if hasattr(ancestor, "parentWidget") else None
    return "Asia/Tehran"


def _resolve_ancestor_language(widget, _visited=None) -> str:
    visited = _visited if _visited is not None else set()
    ancestor = widget
    while ancestor is not None:
        obj_id = id(ancestor)
        if obj_id in visited:
            break
        visited.add(obj_id)
        if hasattr(ancestor, "get_active_language"):
            try:
                return str(ancestor.get_active_language() or "fa")
            except (AttributeError, RuntimeError, TypeError, ValueError):
                pass
        if hasattr(ancestor, "db") and getattr(ancestor, "db", None) is not None:
            try:
                return str(ancestor.db.cfg.get("language", "fa") or "fa")
            except (AttributeError, RuntimeError, TypeError, ValueError):
                pass
        ancestor = ancestor.parentWidget() if hasattr(ancestor, "parentWidget") else None
    return "fa"


class JalaliCalendarDialog(QDialog):
    """
    پنجره گرافیکی انتخاب تاریخ مطابق با تقویم فعال برنامه (شمسی / قمری / میلادی)
    """

    def __init__(self, initial_date_str, parent=None, cal_format=None):
        super().__init__(parent)
        self.cal_format = _resolve_ancestor_calendar(parent, cal_format)
        self.setWindowTitle(_CALENDAR_TITLES.get(self.cal_format, "انتخاب تاریخ"))
        self.setLayoutDirection(Qt.RightToLeft)
        self.setFixedSize(470, 438)
        self.selected_date = initial_date_str

        dark = resolve_active_dark_theme(parent=parent)
        self.setPalette(build_theme_palette(dark))

        self._calendar_colors = {
            "surface": "#263244" if dark else "#ffffff",
            "base": "#1e293b" if dark else "#f8fafc",
            "text": "#e5eaf2" if dark else "#0f172a",
            "muted": "#aab6c8" if dark else "#475569",
            "border": "#46556c" if dark else "#cbd5e1",
            "selected": "#2563eb",
            "disabled": "#334155" if dark else "#e2e8f0",
        }
        colors = self._calendar_colors
        self.setStyleSheet(
            f"QDialog {{ background: {colors['base']}; color: {colors['text']}; }}"
            f"QLabel {{ color: {colors['text']}; }}"
            f"QComboBox {{ background: {colors['surface']}; color: {colors['text']}; "
            f"border: 1px solid {colors['border']}; border-radius: 6px; padding: 5px; min-height: 30px; }}"
            f"QComboBox QAbstractItemView {{ background: {colors['surface']}; color: {colors['text']}; "
            f"selection-background-color: {colors['selected']}; selection-color: #ffffff; }}"
            f"QPushButton {{ background: {colors['surface']}; color: {colors['text']}; "
            f"border: 1px solid {colors['border']}; border-radius: 6px; padding: 6px 10px; }}"
            f"QPushButton:hover {{ border: 1px solid {colors['selected']}; }}"
        )

        y_min, y_max = _default_bounds_for(self.cal_format)
        try:
            normalized_init = convert_date(
                initial_date_str,
                detect_date_calendar(initial_date_str, self.cal_format),
                self.cal_format,
            )
            p = [int(x) for x in normalize_digits(normalized_init).split("/")]
            self.cur_year, self.cur_month, self.cur_day = p[0], p[1], p[2]
            if not (y_min <= self.cur_year <= y_max):
                raise ValueError("Out of calendar bounds")
        except Exception:
            today_str = get_today_date(self.cal_format)
            p = [int(x) for x in today_str.split("/")]
            self.cur_year, self.cur_month, self.cur_day = p[0], p[1], p[2]

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)
        nav = QVBoxLayout()
        nav.setSpacing(3)
        controls_grid = QGridLayout()
        controls_grid.setContentsMargins(0, 0, 0, 0)
        controls_grid.setHorizontalSpacing(10)
        controls_grid.setVerticalSpacing(8)
        controls_grid.setColumnStretch(0, 1)
        controls_grid.setColumnStretch(1, 1)

        self.cb_year = QComboBox()
        self.cb_year.setEditable(True)
        self.cb_year.addItems([str(year) for year in range(y_min, y_max + 1)])
        self.cb_year.setInsertPolicy(QComboBox.NoInsert)
        self.cb_year.setCurrentText(str(self.cur_year))
        self.cb_year.setMinimumHeight(38)
        self.cb_year.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.cb_year.lineEdit().setAlignment(Qt.AlignCenter)
        self.cb_year.lineEdit().setValidator(QIntValidator(y_min, y_max, self.cb_year))
        self.cb_year.setStyleSheet("font-size: 15px; font-weight: bold;")
        self.cb_year.currentTextChanged.connect(self._refresh_grid)

        self.cb_month = QComboBox()
        self.cb_month.setMinimumHeight(38)
        self.cb_month.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.cb_month.setStyleSheet("font-size: 15px; font-weight: bold;")
        months = _CALENDAR_MONTHS.get(self.cal_format, _CALENDAR_MONTHS[CALENDAR_JALALI])
        for idx, m in enumerate(months, 1):
            self.cb_month.addItem(f"{idx:02d} - {m}", idx)
        self.cb_month.setCurrentIndex(max(0, min(11, self.cur_month - 1)))
        self.cb_month.currentIndexChanged.connect(self._refresh_grid)

        self.cb_day = QComboBox()
        self.cb_day.setMinimumHeight(38)
        self.cb_day.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.cb_day.setStyleSheet("font-size: 15px; font-weight: bold;")
        self.cb_day.addItems([f"{day:02d}" for day in range(1, 32)])
        self.cb_day.setCurrentIndex(max(0, min(30, self.cur_day - 1)))
        self.cb_day.activated.connect(self._on_day_combo_activated)

        is_en_dlg = _resolve_ancestor_language(self.parentWidget()) == "en"
        btn_today = QPushButton("Go to Today" if is_en_dlg else "برو به امروز")
        btn_today.setMinimumHeight(38)
        btn_today.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        btn_today.clicked.connect(self._go_today)

        lbl_y = QLabel("Year:" if is_en_dlg else "سال:")
        lbl_y.setStyleSheet("font-weight: bold; font-size: 14px;")
        lbl_m = QLabel("Month:" if is_en_dlg else "ماه:")
        lbl_m.setStyleSheet("font-weight: bold; font-size: 14px;")
        lbl_d = QLabel("Day:" if is_en_dlg else "روز:")
        lbl_d.setStyleSheet("font-weight: bold; font-size: 14px;")

        year_cell = QWidget()
        year_cell_layout = QHBoxLayout(year_cell)
        year_cell_layout.setContentsMargins(0, 0, 0, 0)
        year_cell_layout.setSpacing(6)
        year_cell_layout.addWidget(lbl_y)
        year_cell_layout.addWidget(self.cb_year, 1)

        month_cell = QWidget()
        month_cell_layout = QHBoxLayout(month_cell)
        month_cell_layout.setContentsMargins(0, 0, 0, 0)
        month_cell_layout.setSpacing(6)
        month_cell_layout.addWidget(lbl_m)
        month_cell_layout.addWidget(self.cb_month, 1)

        day_cell = QWidget()
        day_cell_layout = QHBoxLayout(day_cell)
        day_cell_layout.setContentsMargins(0, 0, 0, 0)
        day_cell_layout.setSpacing(6)
        day_cell_layout.addWidget(lbl_d)
        day_cell_layout.addWidget(self.cb_day, 1)

        controls_grid.addWidget(year_cell, 0, 0)
        controls_grid.addWidget(btn_today, 0, 1)
        controls_grid.addWidget(month_cell, 1, 0)
        controls_grid.addWidget(day_cell, 1, 1)
        nav.addLayout(controls_grid)
        layout.addLayout(nav)
        self.lbl_hijri_method_note = QLabel("")
        self.lbl_hijri_method_note.setWordWrap(True)
        self.lbl_hijri_method_note.setAlignment(Qt.AlignCenter)
        self.lbl_hijri_method_note.setStyleSheet(
            f"font-size: 11px; color: {colors['muted']}; font-weight: 600;"
        )
        self.lbl_hijri_method_note.setVisible(False)
        layout.addWidget(self.lbl_hijri_method_note)

        self.grid = QGridLayout()
        self.grid.setSpacing(5)
        days_header = ["ش", "ی", "د", "س", "چ", "پ", "ج"]
        for col, d_name in enumerate(days_header):
            lbl = QLabel(d_name)
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setStyleSheet(
                f"font-weight: bold; font-size: 14px; color: {colors['muted']}; padding: 4px;"
            )
            lbl.setMinimumHeight(30)
            self.grid.addWidget(lbl, 0, col)

        self.day_buttons = []
        for r in range(1, 7):
            for c in range(7):
                btn = QPushButton("")
                btn.setFixedSize(50, 42)
                btn.setStyleSheet(
                    f"background: {colors['surface']}; color: {colors['text']}; "
                    f"font-size: 15px; font-weight: bold; border: 1px solid {colors['border']}; "
                    "border-radius: 6px;"
                )
                btn.clicked.connect(self._on_day_clicked)
                self.grid.addWidget(btn, r, c)
                self.day_buttons.append(btn)

        layout.addLayout(self.grid)
        self._refresh_grid()

    def _go_today(self):
        today_str = get_today_date(self.cal_format, tz_name=_resolve_ancestor_timezone(self.parentWidget()))
        ty, tm, td = [int(x) for x in today_str.split("/")]
        self.cb_year.setCurrentText(str(ty))
        self.cb_month.setCurrentIndex(tm - 1)
        self.cb_day.setCurrentIndex(td - 1)
        self.selected_date = today_str
        self.accept()

    def _on_day_combo_activated(self, index):
        try:
            year = int(normalize_digits(self.cb_year.currentText()))
            month = int(self.cb_month.currentData())
            day = int(self.cb_day.itemText(index))
            y_min, y_max = _CALENDAR_YEAR_BOUNDS.get(self.cal_format, (1390, 1600))
            if not (y_min <= year <= y_max):
                return
            to_gregorian_date(year, month, day, self.cal_format)
        except (TypeError, ValueError, OverflowError):
            return
        self.selected_date = f"{year:04d}/{month:02d}/{day:02d}"
        self.accept()

    def _refresh_grid(self):
        # Clear the calendar first; typing an incomplete year must never crash the dialog.
        colors = self._calendar_colors
        for button in self.day_buttons:
            button.setText("")
            button.setEnabled(0)
            button.setStyleSheet(
                f"background: {colors['disabled']}; color: {colors['muted']}; "
                "border: none; border-radius: 6px;"
            )

        raw_year = normalize_digits(self.cb_year.currentText()).strip()
        try:
            year = int(raw_year)
        except (TypeError, ValueError):
            if hasattr(self, "lbl_hijri_method_note"):
                self.lbl_hijri_method_note.setVisible(False)
            return
        y_min, y_max = _default_bounds_for(self.cal_format)
        if not y_min <= year <= y_max:
            if hasattr(self, "lbl_hijri_method_note"):
                self.lbl_hijri_method_note.setVisible(False)
            return

        if hasattr(self, "lbl_hijri_method_note"):
            if (
                self.cal_format == CALENDAR_HIJRI
                and get_hijri_conversion_method(year) == HIJRI_METHOD_TABULAR_EXTRAPOLATED
            ):
                if _resolve_ancestor_language(self.parentWidget()) == "en":
                    self.lbl_hijri_method_note.setText(
                        "Note: Years after 1500 AH use tabular calendar extrapolation (outside Umm al-Qura)."
                    )
                else:
                    self.lbl_hijri_method_note.setText(
                        "یادداشت: سال‌های بعد از ۱۵۰۰ هـ.ق با تقویم حسابی تعمیم‌یافته (خارج از ام‌القری) محاسبه می‌شوند."
                    )
                self.lbl_hijri_method_note.setVisible(True)
            else:
                self.lbl_hijri_method_note.setVisible(False)

        month = self.cb_month.currentData()
        if month is None:
            return
        try:
            first_greg = to_gregorian_date(year, int(month), 1, self.cal_format)
            max_days = get_calendar_month_days(year, int(month), self.cal_format)
        except (TypeError, ValueError):
            return
        # Grid columns run Sat (0) .. Fri (6). Python date.weekday(): Mon=0 .. Sun=6 -> Sat=(wd+2)%7
        start_weekday = (first_greg.weekday() + 2) % 7

        for day_index in range(self.cb_day.count()):
            item = self.cb_day.model().item(day_index)
            if item is not None:
                flags = item.flags()
                if day_index < max_days:
                    item.setFlags(flags | Qt.ItemIsEnabled)
                else:
                    item.setFlags(flags & ~Qt.ItemIsEnabled)

        for day in range(1, max_days + 1):
            index = start_weekday + day - 1
            if index >= len(self.day_buttons):
                break
            button = self.day_buttons[index]
            button.setText(str(day))
            button.setEnabled(1)
            if year == self.cur_year and month == self.cur_month and day == self.cur_day:
                button.setStyleSheet(
                    f"background-color: {colors['selected']}; color: white; "
                    "font-size: 15px; font-weight: bold; border-radius: 6px;"
                )
            else:
                button.setStyleSheet(
                    f"background-color: {colors['surface']}; color: {colors['text']}; "
                    f"font-size: 15px; font-weight: bold; border: 1px solid {colors['border']}; "
                    "border-radius: 6px;"
                )

    def _on_day_clicked(self):
        btn = self.sender()
        if not btn.text():
            return
        d = int(btn.text())
        try:
            y = int(normalize_digits(self.cb_year.currentText()))
        except (TypeError, ValueError):
            return
        m = self.cb_month.currentData()
        y_min, y_max = _default_bounds_for(self.cal_format)
        if m is None or not y_min <= y <= y_max:
            return
        try:
            to_gregorian_date(y, int(m), d, self.cal_format)
        except ValueError:
            return
        self.selected_date = f"{y:04d}/{int(m):02d}/{d:02d}"
        self.accept()


class JalaliDateEdit(QWidget):
    """
    فیلد تاریخ ۳ کادره (روز / ماه / سال) منطبق با تقویم فعال برنامه (شمسی، قمری، میلادی)
    """

    dateChanged = Signal(str)

    def __init__(self, default_today=True, parent=None, calendar_format=None):
        super().__init__(parent)
        self._explicit_calendar_format = (
            CALENDAR_LOOKUP.get(calendar_format, CALENDAR_JALALI) if calendar_format else None
        )
        self.setLayoutDirection(Qt.RightToLeft)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        self.ed_day = QLineEdit()
        self.ed_day.setFixedWidth(50)
        self.ed_day.setFixedHeight(36)
        self.ed_day.setStyleSheet("font-size: 12px; padding: 2px;")
        self.ed_day.setMaxLength(2)
        self.ed_day.setAlignment(Qt.AlignCenter)
        self.ed_day.setPlaceholderText("روز")

        self.ed_month = QLineEdit()
        self.ed_month.setFixedWidth(50)
        self.ed_month.setFixedHeight(36)
        self.ed_month.setStyleSheet("font-size: 12px; padding: 2px;")
        self.ed_month.setMaxLength(2)
        self.ed_month.setAlignment(Qt.AlignCenter)
        self.ed_month.setPlaceholderText("ماه")

        self.ed_year = QLineEdit()
        self.ed_year.setFixedWidth(68)
        self.ed_year.setFixedHeight(36)
        self.ed_year.setStyleSheet("font-size: 12px; padding: 2px;")
        self.ed_year.setMaxLength(4)
        self.ed_year.setAlignment(Qt.AlignCenter)
        self.ed_year.setPlaceholderText("سال")

        self.btn_cal = QPushButton("📅")
        self.btn_cal.setFixedSize(34, 36)
        self.btn_cal.setToolTip("انتخاب از تقویم شمسی")
        self.btn_cal.clicked.connect(self._open_calendar)

        # چیدمان راست به چپ: روز / ماه / سال
        layout.addWidget(self.ed_day)
        layout.addWidget(QLabel("/"))
        layout.addWidget(self.ed_month)
        layout.addWidget(QLabel("/"))
        layout.addWidget(self.ed_year)
        layout.addWidget(self.btn_cal)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumWidth(148)
        self.setMaximumWidth(244)

        self.ed_day.textEdited.connect(self._on_day_edited)
        self.ed_month.textEdited.connect(self._on_month_edited)
        self.ed_year.textEdited.connect(self._on_year_edited)

        self._update_calendar_tooltip()
        if default_today:
            self.set_date(get_today_date(self.get_calendar_format(), tz_name=_resolve_ancestor_timezone(self.parentWidget())))

    def get_calendar_format(self) -> str:
        if self._explicit_calendar_format:
            return CALENDAR_LOOKUP.get(self._explicit_calendar_format, CALENDAR_JALALI)
        return _resolve_ancestor_calendar(self.parentWidget(), None)

    def _update_calendar_tooltip(self):
        cal = self.get_calendar_format()
        self.btn_cal.setToolTip(
            {
                CALENDAR_JALALI: "انتخاب از تقویم شمسی",
                CALENDAR_HIJRI: "انتخاب از تقویم قمری",
                CALENDAR_GREGORIAN: "انتخاب از تقویم میلادی",
            }.get(cal, "انتخاب از تقویم")
        )

    def set_calendar_format(self, cal_type: str, convert_existing: bool = False):
        target = CALENDAR_LOOKUP.get(cal_type, CALENDAR_JALALI)
        old_cal = self.get_calendar_format()
        current = self.get_date() if convert_existing else ""
        self._explicit_calendar_format = target
        self._update_calendar_tooltip()
        if convert_existing and current:
            self.set_date(convert_date(current, old_cal, target, auto_detect_origin=False))

    def _clean_num(self, line_edit):
        txt = normalize_digits(line_edit.text())
        clean = "".join(c for c in txt if c.isdigit())
        if clean != line_edit.text():
            line_edit.blockSignals(True)
            line_edit.setText(clean)
            line_edit.blockSignals(False)
        return clean

    def _active_year_month_bounds(self) -> tuple[int, int]:
        cal = self.get_calendar_format()
        y_min, y_max = _default_bounds_for(cal)
        raw_y = normalize_digits(self.ed_year.text()).strip()
        raw_m = normalize_digits(self.ed_month.text()).strip()
        try:
            m_val = int(raw_m) if raw_m and 1 <= int(raw_m) <= 12 else 0
        except ValueError:
            m_val = 0
        if m_val == 0:
            return y_min, 31
        try:
            if len(raw_y) == 4:
                y_val = int(raw_y)
                if y_min <= y_val <= y_max:
                    return y_val, get_calendar_month_days(y_val, m_val, cal)
        except ValueError:
            pass
        return y_min, get_calendar_month_days(y_min, m_val, cal) if cal != CALENDAR_JALALI else (31 if m_val <= 6 else 30)

    def _clamp_day_to_month_if_needed(self):
        c_day = self._clean_num(self.ed_day)
        if not c_day:
            return
        d_val = int(c_day)
        _y_ref, max_d = self._active_year_month_bounds()
        if d_val == 0 and len(c_day) == 2:
            self.ed_day.blockSignals(True)
            self.ed_day.setText("01")
            self.ed_day.blockSignals(False)
        elif d_val > max_d:
            self.ed_day.blockSignals(True)
            self.ed_day.setText(f"{max_d:02d}")
            self.ed_day.blockSignals(False)

    def _on_day_edited(self):
        c = self._clean_num(self.ed_day)
        if len(c) == 2:
            d_val = int(c)
            _y_ref, max_d = self._active_year_month_bounds()
            if d_val <= 0:
                self.ed_day.setText("01")
            elif d_val > max_d:
                self.ed_day.setText(f"{max_d:02d}")
            self.ed_month.setFocus()
            self.ed_month.selectAll()
        self.dateChanged.emit(self.get_date())

    def _on_month_edited(self):
        c = self._clean_num(self.ed_month)
        if len(c) == 2:
            m_val = int(c)
            if m_val <= 0:
                self.ed_month.setText("01")
            elif m_val > 12:
                self.ed_month.setText("12")
            self._clamp_day_to_month_if_needed()
            self.ed_year.setFocus()
            self.ed_year.selectAll()
        self.dateChanged.emit(self.get_date())

    def _on_year_edited(self):
        c = self._clean_num(self.ed_year)
        if len(c) == 4:
            cal = self.get_calendar_format()
            y_min, y_max = _default_bounds_for(cal)
            y_val = int(c)
            if y_val < y_min:
                self.ed_year.blockSignals(True)
                self.ed_year.setText(str(y_min))
                self.ed_year.blockSignals(False)
            elif y_val > y_max:
                self.ed_year.blockSignals(True)
                self.ed_year.setText(str(y_max))
                self.ed_year.blockSignals(False)
            self._clamp_day_to_month_if_needed()
        self.dateChanged.emit(self.get_date())

    def _open_calendar(self):
        cal = self.get_calendar_format()
        self._update_calendar_tooltip()
        dlg = JalaliCalendarDialog(self.get_date(), self, cal_format=cal)
        if dlg.exec() == QDialog.Accepted:
            self.set_date(dlg.selected_date)

    def has_incomplete_or_invalid_input(self) -> bool:
        year = normalize_digits(self.ed_year.text()).strip()
        month = normalize_digits(self.ed_month.text()).strip()
        day = normalize_digits(self.ed_day.text()).strip()
        if not (year or month or day):
            return False
        return self.get_date() == ""

    def get_date(self) -> str:
        year = normalize_digits(self.ed_year.text()).strip()
        month = normalize_digits(self.ed_month.text()).strip()
        day = normalize_digits(self.ed_day.text()).strip()
        if not (year and month and day):
            return ""
        if len(year) < 4:
            return ""
        try:
            y, m, d = int(year), int(month), int(day)
        except (TypeError, ValueError):
            return ""
        cal = self.get_calendar_format()
        y_min, y_max = _default_bounds_for(cal)
        if not (y_min <= y <= y_max and 1 <= m <= 12 and 1 <= d <= 31):
            return ""
        try:
            to_gregorian_date(y, m, d, cal)
        except (TypeError, ValueError, OverflowError):
            return ""
        return f"{y:04d}/{m:02d}/{d:02d}"

    def set_date(self, date_str: str):
        raw = normalize_digits(str(date_str or "")).strip()
        if not raw:
            for editor in (self.ed_year, self.ed_month, self.ed_day):
                editor.clear()
            self.dateChanged.emit("")
            return
        cal = self.get_calendar_format()
        try:
            if parse_utc_instant(raw) is not None or ("-" in raw and re.match(r"^\d{4}-\d{1,2}-\d{1,2}", raw)):
                raw = format_date_for_display(raw, cal_type=cal, tz_name=_resolve_ancestor_timezone(self.parentWidget()))
            else:
                src_cal = detect_date_calendar(raw, fallback_cal=cal)
                if src_cal != cal:
                    raw = convert_date(raw, src_cal, cal, auto_detect_origin=True)
            parts = raw.replace("-", "/").split("/")
            if len(parts) != 3 or not all(part.strip() for part in parts):
                raise ValueError("Invalid date")
            y, m, d = int(parts[0].strip()), int(parts[1].strip()), int(parts[2].strip())
            y_min, y_max = _default_bounds_for(cal)
            if not (y_min <= y <= y_max):
                raise ValueError("Year out of bounds")
            to_gregorian_date(y, m, d, cal)
            self.ed_year.setText(f"{y:04d}")
            self.ed_month.setText(f"{m:02d}")
            self.ed_day.setText(f"{d:02d}")
            self.dateChanged.emit(self.get_date())
        except (TypeError, ValueError, OverflowError):
            for editor in (self.ed_year, self.ed_month, self.ed_day):
                editor.clear()
            self.dateChanged.emit("")


class DynamicSpecsWidget(QGroupBox):
    """
    ویجت زیرمجموعه‌ها و مشخصات فنی کالا مبتنی بر تنظیمات پویای پایگاه داده (فاقد هرگونه ساختار هاردکدشده در سورس)
    """

    def __init__(self, parent=None, *, external_sub_combo=None, external_sub_label=None):
        super().__init__("مشخصات فنی کالا", parent)
        self.setLayoutDirection(Qt.RightToLeft)
        self.setAlignment(Qt.AlignRight)
        self._external_sub_combo = external_sub_combo
        self._external_sub_label = external_sub_label
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(10, 14, 10, 10)
        self.form_widget = QWidget()
        self.form_layout = QFormLayout(self.form_widget)
        self.form_widget.setLayoutDirection(Qt.RightToLeft)
        self.form_layout.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.form_layout.setFormAlignment(Qt.AlignRight | Qt.AlignTop)
        self.form_layout.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        self.form_layout.setContentsMargins(4, 4, 4, 4)
        self.form_layout.setHorizontalSpacing(12)
        self.form_layout.setVerticalSpacing(12)
        self.form_scroll = SmoothScrollArea(self)
        self.form_scroll.setWidget(self.form_widget)
        self.form_scroll.setWidgetResizable(True)
        self.form_scroll.setMinimumHeight(80)
        self.form_scroll.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.form_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.form_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.main_layout.addWidget(self.form_scroll)
        self.current_category = ""
        self.fields = {}
        self._custom_field_widgets = {}
        self.cb_sub = self._external_sub_combo
        self._custom_field_callback = None
        if self._external_sub_combo is not None:
            self._external_sub_combo.currentTextChanged.connect(self._notify_custom_field_callback)

    def set_custom_field_callback(self, callback):
        """Store bound callbacks weakly to avoid cycle."""
        if not callable(callback):
            self._custom_field_callback = None
        elif getattr(callback, "__self__", None) is not None:
            self._custom_field_callback = weakref.WeakMethod(callback)
        else:
            self._custom_field_callback = callback

    def _notify_custom_field_callback(self, *_):
        callback = self._custom_field_callback
        if isinstance(callback, weakref.WeakMethod):
            callback = callback()
        if callback is not None:
            callback()

    def _clear_form(self):
        while self.form_layout.count():
            item = self.form_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.fields.clear()
        self._custom_field_widgets.clear()
        self.cb_sub = self._external_sub_combo

    def _apply_compact_form_layouts(self):
        """Keep RTL field captions compact while giving editors consistent spacing."""
        layouts = [self.form_layout]
        for form_layout in layouts:
            try:
                form_layout.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
                form_layout.setFormAlignment(Qt.AlignRight | Qt.AlignTop)
                form_layout.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
                form_layout.setHorizontalSpacing(12)
                form_layout.setVerticalSpacing(12)
                for row in range(form_layout.rowCount()):
                    field_item = form_layout.itemAt(row, QFormLayout.FieldRole)
                    field_widget = field_item.widget() if field_item else None
                    label_widget = (
                        form_layout.labelForField(field_widget)
                        if field_widget is not None else None
                    )
                    if isinstance(label_widget, QLabel):
                        label_widget.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                        label_widget.setLayoutDirection(Qt.RightToLeft)
                        label_widget.setSizePolicy(
                            QSizePolicy.Maximum, QSizePolicy.Fixed
                        )
                        label_widget.setMinimumWidth(72)
                        label_widget.setMaximumWidth(
                            max(100, min(220, label_widget.sizeHint().width() + 8))
                        )
                        label_widget.setWordWrap(False)
                    if field_widget is not None:
                        field_widget.setMinimumHeight(
                            max(30, field_widget.minimumHeight())
                        )
                        field_widget.setSizePolicy(
                            QSizePolicy.Expanding, QSizePolicy.Fixed
                        )
            except RuntimeError:
                continue

    def set_subcategory_label(self, label: str):
        """Customize the caption associated with the category-specific subcategory selector."""
        clean = str(label or "زیرمجموعه").strip() or "زیرمجموعه"
        if self._external_sub_label is not None:
            self._external_sub_label.setText(f"{clean}:")
            return
        if self.cb_sub is None:
            return
        label_widget = self.form_layout.labelForField(self.cb_sub)
        if label_widget is not None:
            label_widget.setText(f"{clean}:")

    def set_category(self, category: str):
        self.current_category = str(category or "").strip()
        self._clear_form()

        is_other = normalize_catalog_label(self.current_category) == normalize_catalog_label("سایر موارد")
        if self._external_sub_combo is not None:
            self.cb_sub = self._external_sub_combo
            self.cb_sub.setEditable(is_other)
            if is_other:
                self.cb_sub.setToolTip("زیرمجموعه را انتخاب کنید یا نام دلخواه را تایپ کنید")
            else:
                self.cb_sub.setToolTip("زیرمجموعه را از فهرست انتخاب کنید")
        else:
            self.cb_sub = SearchableComboBox()
            self.cb_sub.setEditable(is_other)
            if is_other:
                self.cb_sub.setToolTip("زیرمجموعه را انتخاب کنید یا نام دلخواه را تایپ کنید")
            else:
                self.cb_sub.setToolTip("زیرمجموعه را از فهرست انتخاب کنید")
            self.cb_sub.currentTextChanged.connect(self._notify_custom_field_callback)
            self.form_layout.addRow("زیرمجموعه:", self.cb_sub)
        self._apply_compact_form_layouts()

    def apply_custom_catalog(self, subcategories=None, custom_fields=None):
        """Apply user-managed subcategories and extra specification fields."""
        if self.cb_sub is not None and isinstance(subcategories, list):
            current = self.cb_sub.currentText()
            clean_subcategories = _unique_catalog_labels(subcategories)
            current_key = normalize_catalog_label(current)
            self.cb_sub.blockSignals(True)
            self.cb_sub.clear()
            self.cb_sub.addItems(clean_subcategories)
            is_other = normalize_catalog_label(self.current_category) == normalize_catalog_label("سایر موارد")
            self.cb_sub.setEditable(is_other)
            if is_other:
                self.cb_sub.setToolTip("زیرمجموعه را انتخاب کنید یا نام دلخواه را تایپ کنید")
            else:
                self.cb_sub.setToolTip("زیرمجموعه را از فهرست انتخاب کنید")
            selected_index = next(
                (i for i, value in enumerate(clean_subcategories)
                 if normalize_catalog_label(value) == current_key),
                -1,
            )
            if selected_index >= 0:
                self.cb_sub.setCurrentIndex(selected_index)
            elif clean_subcategories:
                self.cb_sub.setCurrentIndex(0)
            else:
                self.cb_sub.setCurrentText("")
            self.cb_sub.blockSignals(False)

        for field_name, widget in list(self._custom_field_widgets.items()):
            if self.fields.get(field_name) is widget:
                self.fields.pop(field_name, None)
            try:
                row, _role = self.form_layout.getWidgetPosition(widget)
                if row >= 0:
                    self.form_layout.removeRow(row)
            except RuntimeError:
                pass
        self._custom_field_widgets.clear()

        if not isinstance(custom_fields, list):
            return
        seen_custom_names = set()
        for definition in custom_fields:
            if not isinstance(definition, dict):
                continue
            field_name = str(definition.get("name", "")).strip()
            if normalize_catalog_label(field_name) == normalize_catalog_label("مشخصه"):
                field_name = "مشخصات"
            normalized_name = normalize_catalog_label(field_name)
            if not field_name or not normalized_name or normalized_name in seen_custom_names:
                continue
            seen_custom_names.add(normalized_name)
            form_label = field_name
            raw_values = definition.get("values", [])
            values = [
                str(value).strip() for value in raw_values
                if str(value).strip()
            ] if isinstance(raw_values, list) else []

            existing_key = next(
                (
                    key for key in self.fields
                    if normalize_catalog_label(key) == normalized_name
                ),
                None,
            )
            existing_widget = self.fields.get(existing_key) if existing_key is not None else None
            if existing_widget is not None:
                try:
                    if existing_key != field_name:
                        self.fields.pop(existing_key, None)
                        self.fields[field_name] = existing_widget
                    if isinstance(existing_widget, QComboBox):
                        current_value = existing_widget.currentText()
                        existing_widget.blockSignals(True)
                        existing_widget.clear()
                        existing_widget.addItem("")
                        existing_widget.addItems(list(dict.fromkeys(values)))
                        if current_value in values:
                            existing_widget.setCurrentText(current_value)
                        existing_widget.blockSignals(False)
                    field_label = self.form_layout.labelForField(existing_widget)
                    if isinstance(field_label, QLabel):
                        field_label.setText(f"{form_label}:")
                    existing_widget.setToolTip(f"مشخصات فنی: {form_label}")
                    continue
                except RuntimeError:
                    self.fields.pop(field_name, None)
                    self.fields.pop(existing_key, None)
                    existing_widget = None

            if values:
                widget = SearchableComboBox()
                widget.addItem("")
                widget.addItems(list(dict.fromkeys(values)))
            else:
                widget = SmartLineEdit()
            widget.setToolTip(f"مشخصات فنی: {form_label}")
            self.fields[field_name] = widget
            self._custom_field_widgets[field_name] = widget
            self.form_layout.addRow(f"{form_label}:", widget)

        specs_key = next((k for k in list(self.fields.keys()) if normalize_catalog_label(k) == normalize_catalog_label("مشخصات")), None)
        if specs_key is not None:
            spec_widget = self.fields.pop(specs_key)
            self.fields[specs_key] = spec_widget
            try:
                row, _ = self.form_layout.getWidgetPosition(spec_widget)
                if row >= 0 and row < self.form_layout.rowCount() - 1:
                    res = self.form_layout.takeRow(row)
                    if res.labelItem and res.labelItem.widget():
                        self.form_layout.addRow(res.labelItem.widget(), spec_widget)
                    else:
                        self.form_layout.addRow(spec_widget)
            except Exception:
                pass

        self._apply_compact_form_layouts()

    def get_sub_category(self) -> str:
        if self.cb_sub:
            if self.cb_sub.isEditable() and self.cb_sub.lineEdit():
                return self.cb_sub.lineEdit().text().strip()
            return self.cb_sub.currentText().strip()
        return ""

    def set_sub_category(self, sub_text: str):
        if self.cb_sub and sub_text:
            idx = self.cb_sub.findText(sub_text)
            if idx >= 0:
                self.cb_sub.setCurrentIndex(idx)
            else:
                if self.cb_sub.isEditable():
                    self.cb_sub.setEditText(sub_text)
                else:
                    self.cb_sub.addItem(sub_text)
                    self.cb_sub.setCurrentText(sub_text)

    def get_specs_dict(self) -> dict:
        res = {}
        for k, w in self.fields.items():
            val = w.currentText() if isinstance(w, QComboBox) else w.text()
            if val.strip():
                clean_val = val.strip()
                if normalize_catalog_label(k) == normalize_catalog_label("مشخصات") or k in ("Specs", "specs"):
                    res["Specs"] = clean_val
                else:
                    res[k] = clean_val
        return res

    def set_specs_dict(self, data: dict):
        if not isinstance(data, dict):
            return
        for k, val in data.items():
            if k in ("Specs", "specs") or normalize_catalog_label(k) == normalize_catalog_label("مشخصات"):
                target_key = next((f_key for f_key in self.fields if normalize_catalog_label(f_key) == normalize_catalog_label("مشخصات")), None)
                if not target_key:
                    w = SmartLineEdit()
                    self.fields["مشخصات"] = w
                    self.form_layout.addRow("مشخصات:", w)
                    target_key = "مشخصات"
            else:
                target_key = next((f_key for f_key in self.fields if normalize_catalog_label(f_key) == normalize_catalog_label(k)), k)
                if target_key not in self.fields:
                    w = SmartLineEdit()
                    self.fields[target_key] = w
                    self.form_layout.addRow(f"{target_key}:", w)
            if target_key and target_key in self.fields:
                w = self.fields[target_key]
                if isinstance(w, QComboBox):
                    w.setCurrentText(str(val))
                else:
                    w.setText(str(val))


class DynamicDomainValueRow(QWidget):
    """Single row representing one domain/suggested value with input field and dedicated (+) and (-) buttons."""
    removed = Signal(object)
    added_after = Signal(object)
    changed = Signal()

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self.setLayoutDirection(Qt.RightToLeft)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 1, 0, 1)
        layout.setSpacing(6)

        self.ed_value = QLineEdit(text)
        self.ed_value.setPlaceholderText("مقدار پیشنهادی (مثلاً USB 3.0, Type-C, HDMI)...")
        self.ed_value.textChanged.connect(lambda: self.changed.emit())

        self.btn_add = QPushButton("➕")
        self.btn_add.setToolTip("افزودن مقدار جدید بعد از این سطر")
        self.btn_add.setFixedSize(28, 28)
        self.btn_add.clicked.connect(lambda: self.added_after.emit(self))

        self.btn_remove = QPushButton("➖")
        self.btn_remove.setToolTip("حذف این مقدار")
        self.btn_remove.setFixedSize(28, 28)
        self.btn_remove.setObjectName("btnDanger")
        self.btn_remove.clicked.connect(lambda: self.removed.emit(self))

        layout.addWidget(self.ed_value, 1)
        layout.addWidget(self.btn_add)
        layout.addWidget(self.btn_remove)

    def text(self) -> str:
        return self.ed_value.text().strip()

    def setText(self, text: str):
        self.ed_value.setText(text)


class DynamicAttributeValuesWidget(QWidget):
    """Dynamic list view component replacing comma-separated text fields for sub-category domains."""
    valuesChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setLayoutDirection(Qt.RightToLeft)
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(4)

        self.scroll_area = SmoothScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setMinimumHeight(160)
        self.scroll_area.setMaximumHeight(220)

        self.container = QWidget()
        self.rows_layout = QVBoxLayout(self.container)
        self.rows_layout.setContentsMargins(4, 4, 4, 4)
        self.rows_layout.setSpacing(4)
        self.rows_layout.addStretch()

        self.scroll_area.setWidget(self.container)
        main_layout.addWidget(self.scroll_area)

        self.rows = []
        self.add_row("")

    def get_values(self) -> list:
        result = []
        for r in self.rows:
            val = r.text()
            if val and val not in result:
                result.append(val)
        return result

    def _clear_rows(self):
        for r in list(self.rows):
            self.rows_layout.removeWidget(r)
            r.deleteLater()
        self.rows.clear()

    def clear(self):
        self._clear_rows()
        self.add_row("")

    def set_values(self, values_list: list):
        self._clear_rows()
        if not values_list:
            self.add_row("")
            return
        for val in values_list:
            val_str = str(val).strip()
            if val_str:
                self.add_row(val_str)
        if not self.rows:
            self.add_row("")

    def add_row(self, text="", after_row=None):
        row = DynamicDomainValueRow(text, self.container)
        row.removed.connect(self._on_remove_row)
        row.added_after.connect(self._on_add_after)
        row.changed.connect(lambda: self.valuesChanged.emit())

        if after_row is not None and after_row in self.rows:
            idx = self.rows.index(after_row)
            self.rows.insert(idx + 1, row)
            self.rows_layout.insertWidget(idx + 1, row)
        else:
            idx = len(self.rows)
            self.rows.append(row)
            self.rows_layout.insertWidget(idx, row)

        self.valuesChanged.emit()
        return row

    def _on_remove_row(self, row):
        if row in self.rows:
            self.rows.remove(row)
            self.rows_layout.removeWidget(row)
            row.deleteLater()
            if not self.rows:
                self.add_row("")
            self.valuesChanged.emit()

    def _on_add_after(self, row):
        self.add_row("", after_row=row)


class _SidebarBarFacade(QFrame):
    """QTabBar-compatible facade for the right-side hover sidebar navigation rail."""

    def __init__(self, owner):
        super().__init__(owner)
        self._owner = owner
        self.setObjectName("hoverSidebarNav")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMouseTracking(True)

    def count(self) -> int:
        return self._owner.count()

    def tabAt(self, pos) -> int:
        for idx, btn in enumerate(self._owner._buttons):
            top_left = btn.mapTo(self, QPoint(0, 0))
            if QRect(top_left, btn.size()).contains(pos):
                return idx
        return -1

    def enterEvent(self, event):
        self._owner._expand_sidebar()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._owner._schedule_collapse_sidebar()
        super().leaveEvent(event)


class HoverSidebarTabsWidget(QWidget):
    """Right-side hover-expandable sidebar + stacked page area with QTabWidget compatibility API."""

    currentChanged = Signal(int)
    tabBarClicked = Signal(int)

    COLLAPSED_WIDTH = 56
    EXPANDED_WIDTH = 224

    def _compute_expanded_width(self) -> int:
        f = QFont(self.font())
        f.setBold(True)
        if f.pointSize() > 0:
            f.setPointSize(max(10, f.pointSize()))
        fm = QFontMetrics(f)
        max_w = 0
        for idx in range(len(self._labels)):
            icon_txt = self._icons[idx] if idx < len(self._icons) else ""
            label_txt = self._labels[idx]
            lock_suffix = " 🔒" if idx < len(self._enabled) and not self._enabled[idx] else ""
            sample = f"\u200f{icon_txt}  {label_txt}{lock_suffix}"
            max_w = max(max_w, fm.horizontalAdvance(sample))
        return max(150, min(self.EXPANDED_WIDTH, max_w + 42))

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pages: list[QWidget] = []
        self._titles: list[str] = []
        self._icons: list[str] = []
        self._labels: list[str] = []
        self._enabled: list[bool] = []
        self._tooltips: list[str] = []
        self._buttons: list[QPushButton] = []
        self._current_index: int = -1
        self._expanded: bool = False
        self.setLayoutDirection(Qt.RightToLeft)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        self._sidebar_frame = _SidebarBarFacade(self)
        self._sidebar_frame.setLayoutDirection(Qt.RightToLeft)
        self._sidebar_frame.setMinimumWidth(self.COLLAPSED_WIDTH)
        self._sidebar_frame.setMaximumWidth(self.COLLAPSED_WIDTH)
        self._sidebar_frame.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)

        sidebar_outer = QVBoxLayout(self._sidebar_frame)
        sidebar_outer.setContentsMargins(4, 6, 4, 6)
        sidebar_outer.setSpacing(4)

        self._nav_scroll = SmoothScrollArea(self._sidebar_frame)
        self._nav_scroll.setObjectName("hoverSidebarScroll")
        self._nav_scroll.setLayoutDirection(Qt.RightToLeft)
        self._nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._nav_scroll.setFrameShape(QScrollArea.NoFrame)
        self._nav_scroll.setWidgetResizable(True)
        self._nav_container = QWidget()
        self._nav_container.setObjectName("hoverSidebarContainer")
        self._nav_container.setLayoutDirection(Qt.RightToLeft)
        self._nav_layout = QVBoxLayout(self._nav_container)
        self._nav_layout.setContentsMargins(2, 2, 2, 2)
        self._nav_layout.setSpacing(4)
        self._nav_layout.addStretch(1)
        self._nav_scroll.setWidget(self._nav_container)
        sidebar_outer.addWidget(self._nav_scroll, 1)

        self._stack = QStackedWidget(self)
        self._stack.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        root.addWidget(self._sidebar_frame, 0)
        root.addWidget(self._stack, 1)

        self._leave_timer = QTimer(self)
        self._leave_timer.setSingleShot(True)
        self._leave_timer.setInterval(120)
        self._leave_timer.timeout.connect(self._collapse_sidebar)

        self._anim_min = QPropertyAnimation(self._sidebar_frame, b"minimumWidth", self)
        self._anim_min.setDuration(140)
        self._anim_min.setEasingCurve(QEasingCurve.OutCubic)
        self._anim_max = QPropertyAnimation(self._sidebar_frame, b"maximumWidth", self)
        self._anim_max.setDuration(140)
        self._anim_max.setEasingCurve(QEasingCurve.OutCubic)

    @staticmethod
    def _split_icon_and_label(title: str) -> tuple[str, str]:
        raw = str(title or "").strip()
        if not raw:
            return "•", ""
        parts = raw.split(" ", 1)
        if len(parts) == 2 and parts[0]:
            return parts[0].strip(), parts[1].strip()
        return raw[:1], raw

    def _animate_sidebar_width(self, target_w: int):
        cur_w = int(self._sidebar_frame.width() or self.COLLAPSED_WIDTH)
        self._anim_min.stop()
        self._anim_max.stop()
        if QApplication.instance() is None or os.environ.get("QT_QPA_PLATFORM", "") == "offscreen":
            self._sidebar_frame.setMinimumWidth(target_w)
            self._sidebar_frame.setMaximumWidth(target_w)
            return
        self._anim_min.setStartValue(cur_w)
        self._anim_min.setEndValue(target_w)
        self._anim_max.setStartValue(cur_w)
        self._anim_max.setEndValue(target_w)
        self._anim_min.start()
        self._anim_max.start()

    def _refresh_button_labels(self):
        for idx, btn in enumerate(self._buttons):
            icon_txt = self._icons[idx]
            label_txt = self._labels[idx]
            tip_base = self._titles[idx]
            custom_tip = self._tooltips[idx]
            is_enabled = self._enabled[idx]
            is_active = idx == self._current_index
            btn.setProperty("navActive", "true" if is_active else "false")
            btn.setProperty("navLocked", "false" if is_enabled else "true")
            btn.setProperty("navExpanded", "true" if self._expanded else "false")
            cur_dir = self.layoutDirection()
            btn.setLayoutDirection(cur_dir)
            if self._expanded:
                lock_suffix = " 🔒" if not is_enabled else ""
                if cur_dir == Qt.LeftToRight:
                    btn.setText(f"{icon_txt}  {label_txt}{lock_suffix}")
                else:
                    btn.setText(f"\u200f{icon_txt}\u200f  \u200f{label_txt}{lock_suffix}")
                if not is_enabled and custom_tip and custom_tip.strip() not in (label_txt.strip(), tip_base.strip()):
                    btn.setToolTip(custom_tip)
                else:
                    btn.setToolTip("")
            else:
                btn.setText(icon_txt)
                # Sidebar expands on hover to show the visible tab name; suppress redundant name tooltip
                if not is_enabled and custom_tip and custom_tip.strip() not in (label_txt.strip(), tip_base.strip()):
                    btn.setToolTip(custom_tip)
                else:
                    btn.setToolTip("")
            st = btn.style()
            if st is not None:
                st.unpolish(btn)
                st.polish(btn)

    def _expand_sidebar(self):
        self._leave_timer.stop()
        if not self._expanded:
            self._expanded = True
            self._refresh_button_labels()
            self._animate_sidebar_width(self._compute_expanded_width())

    def _schedule_collapse_sidebar(self):
        self._leave_timer.start()

    def _collapse_sidebar(self):
        if self._expanded:
            self._expanded = False
            self._refresh_button_labels()
            self._animate_sidebar_width(self.COLLAPSED_WIDTH)

    def is_sidebar_expanded(self) -> bool:
        return bool(self._expanded)

    def addTab(self, widget: QWidget, title: str) -> int:
        idx = len(self._pages)
        icon_txt, label_txt = self._split_icon_and_label(title)
        self._pages.append(widget)
        self._titles.append(str(title or ""))
        self._icons.append(icon_txt)
        self._labels.append(label_txt)
        self._enabled.append(True)
        self._tooltips.append("")
        self._stack.addWidget(widget)

        btn = QPushButton(icon_txt, self._nav_container)
        btn.setObjectName("hoverSidebarItem")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setMinimumHeight(40)
        btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        btn.setProperty("navActive", "false")
        btn.setProperty("navLocked", "false")
        btn.clicked.connect(lambda _checked=False, b=btn: self._on_nav_button_clicked(b))
        self._buttons.append(btn)
        # Insert just before bottom stretch item
        self._nav_layout.insertWidget(self._nav_layout.count() - 1, btn)
        if self._current_index < 0:
            self._current_index = 0
            self._stack.setCurrentIndex(0)
        self._refresh_button_labels()
        return idx

    def _on_nav_button_clicked(self, btn: QPushButton):
        try:
            idx = self._buttons.index(btn)
        except ValueError:
            return
        self.tabBarClicked.emit(idx)
        if 0 <= idx < len(self._enabled) and self._enabled[idx]:
            self.setCurrentIndex(idx)

    def count(self) -> int:
        return len(self._pages)

    def widget(self, index: int) -> QWidget | None:
        if 0 <= index < len(self._pages):
            return self._pages[index]
        return None

    def indexOf(self, widget: QWidget) -> int:
        try:
            return self._pages.index(widget)
        except ValueError:
            return -1

    def currentIndex(self) -> int:
        return self._current_index

    def currentWidget(self) -> QWidget | None:
        return self.widget(self._current_index)

    def setCurrentIndex(self, index: int):
        if not (0 <= index < len(self._pages)):
            return
        changed = (index != self._current_index)
        self._current_index = index
        self._stack.setCurrentIndex(index)
        self._refresh_button_labels()
        if changed and not self.signalsBlocked():
            self.currentChanged.emit(index)

    def setCurrentWidget(self, widget: QWidget):
        idx = self.indexOf(widget)
        if idx >= 0:
            self.setCurrentIndex(idx)

    def isTabEnabled(self, index: int) -> bool:
        if 0 <= index < len(self._enabled):
            return bool(self._enabled[index])
        return False

    def setTabEnabled(self, index: int, enabled: bool):
        if 0 <= index < len(self._enabled):
            self._enabled[index] = bool(enabled)
            self._refresh_button_labels()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.LayoutDirectionChange:
            cur_dir = self.layoutDirection()
            if hasattr(self, "_sidebar_frame"):
                self._sidebar_frame.setLayoutDirection(cur_dir)
            if hasattr(self, "_nav_scroll"):
                self._nav_scroll.setLayoutDirection(cur_dir)
            if hasattr(self, "_nav_container"):
                self._nav_container.setLayoutDirection(cur_dir)
            if hasattr(self, "_buttons"):
                self._refresh_button_labels()

    def tabText(self, index: int) -> str:
        if 0 <= index < len(self._titles):
            return self._titles[index]
        return ""

    def setTabText(self, index: int, title: str):
        if 0 <= index < len(self._titles):
            icon_txt, label_txt = self._split_icon_and_label(title)
            self._titles[index] = str(title or "")
            self._icons[index] = icon_txt
            self._labels[index] = label_txt
            self._refresh_button_labels()

    def tabToolTip(self, index: int) -> str:
        if 0 <= index < len(self._tooltips):
            return self._tooltips[index]
        return ""

    def setTabToolTip(self, index: int, tip: str):
        if 0 <= index < len(self._tooltips):
            self._tooltips[index] = str(tip or "")
            self._refresh_button_labels()

    def tabBar(self) -> _SidebarBarFacade:
        return self._sidebar_frame


def apply_interactive_cursors(root_widget: QWidget):
    """Ensure every interactive button/checkbox/radio/tab control displays Qt.PointingHandCursor."""
    if not _qt_is_valid(root_widget):
        return
    try:
        from PySide6.QtWidgets import QAbstractButton, QTabBar
        for child in root_widget.findChildren(QAbstractButton):
            child.setCursor(Qt.PointingHandCursor)
        for tb in root_widget.findChildren(QTabBar):
            tb.setCursor(Qt.PointingHandCursor)
    except Exception:
        pass


class SettlementConfigDialog(QDialog):
    """Unified RTL Light/Dark component-based dialog for cash, scheduled cash, multi-cheque, installment & mixed settlements."""

    def __init__(
        self,
        db,
        *,
        total_amount: int = 0,
        settlement_status: str = settlement_domain.PROGRESS_SETTLED,
        settlement_subtype: str = "تسویه نقدی",
        paid_amount: int = 0,
        check_due_date: str = "",
        check_status: str = "pending",
        installment_count: int = 4,
        installment_interval: int = 30,
        installment_start: str = "",
        first_installment_paid: bool = False,
        checks_list: list | None = None,
        components: list | None = None,
        events: list | None = None,
        split_breakdown: dict | None = None,
        counterparty: str = "",
        is_purchase: bool = False,
        allow_excess_credit: bool = False,
        eval_time=None,
        parent=None,
    ):
        super().__init__(parent)
        self.db = db
        self.total_amount = max(0, int(total_amount or 0))
        self.is_purchase = bool(is_purchase)
        self.counterparty = str(counterparty or "").strip()
        self.eval_time = eval_time
        self._direction = (
            settlement_domain.DIRECTION_PAYABLE if self.is_purchase else settlement_domain.DIRECTION_RECEIVABLE
        )
        self._dark_mode = resolve_active_dark_theme(parent=parent, db=db)
        self._events_history: list[dict] = [dict(e) for e in (events or []) if isinstance(e, dict)]
        self._components: list[dict] = self._bootstrap_initial_components(
            components=components,
            settlement_status=settlement_status,
            settlement_subtype=settlement_subtype,
            paid_amount=paid_amount,
            check_due_date=check_due_date,
            check_status=check_status,
            installment_count=installment_count,
            installment_interval=installment_interval,
            installment_start=installment_start,
            first_installment_paid=first_installment_paid,
            checks_list=checks_list,
            split_breakdown=split_breakdown,
        )

        self.setLayoutDirection(Qt.RightToLeft)
        self.setWindowTitle("جزئیات تسویه و مؤلفه‌های پرداخت")
        self.setSizeGripEnabled(True)
        self.setMinimumSize(700, 520)
        self.resize(840, 640)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(8)

        # Header & Derived Status Strip
        hdr_frame = QFrame()
        hdr_frame.setObjectName("settlementHeaderCard")
        hdr_v = QVBoxLayout(hdr_frame)
        hdr_v.setContentsMargins(10, 8, 10, 8)
        hdr_v.setSpacing(6)

        self.lbl_invoice_total = QLabel(f"مبلغ کل سند: {self.total_amount:,} تومان")
        self.lbl_invoice_total.setAlignment(Qt.AlignCenter)
        self.lbl_invoice_total.setStyleSheet("font-weight: bold; font-size: 14px;")
        hdr_v.addWidget(self.lbl_invoice_total)

        badges_row = QHBoxLayout()
        badges_row.setSpacing(8)
        self.lbl_progress_badge = QLabel("")
        self.lbl_progress_badge.setAlignment(Qt.AlignCenter)
        self.lbl_timing_badge = QLabel("")
        self.lbl_timing_badge.setAlignment(Qt.AlignCenter)
        self.lbl_allocated_kpi = QLabel("")
        self.lbl_allocated_kpi.setAlignment(Qt.AlignCenter)
        self.lbl_settled_kpi = QLabel("")
        self.lbl_settled_kpi.setAlignment(Qt.AlignCenter)
        self.lbl_remaining_kpi = QLabel("")
        self.lbl_remaining_kpi.setAlignment(Qt.AlignCenter)
        for lbl in (
            self.lbl_progress_badge,
            self.lbl_timing_badge,
            self.lbl_allocated_kpi,
            self.lbl_settled_kpi,
            self.lbl_remaining_kpi,
        ):
            lbl.setWordWrap(True)
            badges_row.addWidget(lbl, 1)
        hdr_v.addLayout(badges_row)
        outer.addWidget(hdr_frame)

        # Preset Quick Bar
        quick_row = QHBoxLayout()
        quick_row.setSpacing(6)
        btn_preset_settled = QPushButton("نقدی فوری کامل (تسویه شده)")
        btn_preset_settled.setObjectName("btnSecondary")
        btn_preset_settled.clicked.connect(self._preset_full_immediate_cash)
        btn_preset_unsettled = QPushButton("بدهی کامل بدون پرداخت (تسویه نشده)")
        btn_preset_unsettled.setObjectName("btnSecondary")
        btn_preset_unsettled.clicked.connect(self._preset_full_unsettled)
        btn_clear_comps = QPushButton("پاک کردن همه مؤلفه‌ها")
        btn_clear_comps.setObjectName("btnSecondary")
        btn_clear_comps.clicked.connect(self._clear_all_components)
        quick_row.addWidget(btn_preset_settled)
        quick_row.addWidget(btn_preset_unsettled)
        if self._events_history:
            btn_reallocate_rem = QPushButton("بازتخصیص مانده تعهد (حفظ سوابق)")
            btn_reallocate_rem.setObjectName("btnSecondary")
            btn_reallocate_rem.clicked.connect(self._reallocate_remaining_only)
            quick_row.addWidget(btn_reallocate_rem)
        quick_row.addStretch(1)
        quick_row.addWidget(btn_clear_comps)
        outer.addLayout(quick_row)

        # Scrollable main body for responsive small screens
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body_w = QWidget()
        body_l = QVBoxLayout(body_w)
        body_l.setContentsMargins(2, 2, 2, 2)
        body_l.setSpacing(10)

        # Component Composer Tabs
        self.comp_tabs = QTabWidget()
        self.comp_tabs.setLayoutDirection(Qt.RightToLeft)

        # --- Tab 1: Cash (Immediate or Scheduled) ---
        tab_cash = QWidget()
        cash_g = QGridLayout(tab_cash)
        cash_g.setSpacing(8)
        self.cb_cash_mode = QComboBox()
        self.cb_cash_mode.addItem("نقدی فوری (پرداخت قطعی)", "immediate")
        self.cb_cash_mode.addItem("نقدی زمان‌بندی‌شده (دارای سررسید)", "scheduled")
        self.pr_cash_amt = PriceInput(self.db)
        self.dt_cash_due = JalaliDateEdit(default_today=True, parent=self)
        self.ed_cash_ref = QLineEdit()
        self.ed_cash_ref.setPlaceholderText("شماره رسید / فیش / کارت‌خوان (اختیاری)")
        self.ed_cash_note = QLineEdit()
        self.ed_cash_note.setPlaceholderText("یادداشت (اختیاری)")
        self.btn_cash_match_rem = QPushButton("معادل مانده")
        self.btn_cash_match_rem.setObjectName("btnSecondary")
        self.btn_cash_match_rem.clicked.connect(lambda: self._fill_remaining_into(self.pr_cash_amt))
        self.btn_add_cash = QPushButton("➕ افزودن مؤلفه نقدی")
        self.btn_add_cash.clicked.connect(self._add_cash_component)

        cash_g.addWidget(QLabel("نوع پرداخت نقدی:"), 0, 0)
        cash_g.addWidget(self.cb_cash_mode, 0, 1)
        cash_g.addWidget(QLabel("مبلغ (تومان):"), 0, 2)
        amt_c_wrap = QHBoxLayout()
        amt_c_wrap.addWidget(self.pr_cash_amt, 1)
        amt_c_wrap.addWidget(self.btn_cash_match_rem)
        cash_g.addLayout(amt_c_wrap, 0, 3)
        cash_g.addWidget(QLabel("تاریخ سررسید (زمان‌بندی‌شده):"), 1, 0)
        cash_g.addWidget(self.dt_cash_due, 1, 1)
        cash_g.addWidget(QLabel("شماره ارجاع / رسید:"), 1, 2)
        cash_g.addWidget(self.ed_cash_ref, 1, 3)
        cash_g.addWidget(QLabel("یادداشت:"), 2, 0)
        cash_g.addWidget(self.ed_cash_note, 2, 1, 1, 2)
        cash_g.addWidget(self.btn_add_cash, 2, 3)
        self.cb_cash_mode.currentIndexChanged.connect(self._sync_cash_mode_ui)
        self.comp_tabs.addTab(tab_cash, "نقدی (فوری / زمان‌بندی‌شده)")

        # --- Tab 2: Cheque(s) ---
        tab_chk = QWidget()
        chk_g = QGridLayout(tab_chk)
        chk_g.setSpacing(8)
        self.pr_chk_amt = PriceInput(self.db)
        self.ed_chk_num = QLineEdit()
        self.ed_chk_num.setPlaceholderText("شماره / شناسه صیادی چک")
        self.dt_chk_due = JalaliDateEdit(default_today=True, parent=self)
        if check_due_date:
            self.dt_chk_due.set_date(check_due_date)
        self.cb_chk_status = QComboBox()
        for code_c, lbl_c in (
            (settlement_domain.CHECK_STATUS_PENDING, settlement_domain.CHECK_LABEL_PENDING),
            (settlement_domain.CHECK_STATUS_CLEARED, settlement_domain.CHECK_LABEL_CLEARED),
            (settlement_domain.CHECK_STATUS_BOUNCED, settlement_domain.CHECK_LABEL_BOUNCED),
        ):
            self.cb_chk_status.addItem(lbl_c, code_c)
        idx_cs = self.cb_chk_status.findData(settlement_domain.normalize_check_status_code(check_status))
        if idx_cs >= 0:
            self.cb_chk_status.setCurrentIndex(idx_cs)
        self.ed_chk_note = QLineEdit()
        self.ed_chk_note.setPlaceholderText("بانک / توضیحات چک (اختیاری)")
        self.btn_chk_match_rem = QPushButton("معادل مانده")
        self.btn_chk_match_rem.setObjectName("btnSecondary")
        self.btn_chk_match_rem.clicked.connect(lambda: self._fill_remaining_into(self.pr_chk_amt))
        self.btn_add_chk = QPushButton("➕ افزودن فقره چک")
        self.btn_add_chk.clicked.connect(self._add_check_component)

        chk_g.addWidget(QLabel("مبلغ چک (تومان):"), 0, 0)
        amt_chk_wrap = QHBoxLayout()
        amt_chk_wrap.addWidget(self.pr_chk_amt, 1)
        amt_chk_wrap.addWidget(self.btn_chk_match_rem)
        chk_g.addLayout(amt_chk_wrap, 0, 1)
        chk_g.addWidget(QLabel("شماره / صیادی چک:"), 0, 2)
        chk_g.addWidget(self.ed_chk_num, 0, 3)
        chk_g.addWidget(QLabel("تاریخ سررسید:"), 1, 0)
        chk_g.addWidget(self.dt_chk_due, 1, 1)
        chk_g.addWidget(QLabel("وضعیت اولیه چک:"), 1, 2)
        chk_g.addWidget(self.cb_chk_status, 1, 3)
        chk_g.addWidget(QLabel("یادداشت:"), 2, 0)
        chk_g.addWidget(self.ed_chk_note, 2, 1, 1, 2)
        chk_g.addWidget(self.btn_add_chk, 2, 3)
        self.comp_tabs.addTab(tab_chk, "چکی (یک یا چند چک)")

        # --- Tab 3: Installment Plan(s) ---
        tab_inst = QWidget()
        inst_g = QGridLayout(tab_inst)
        inst_g.setSpacing(8)
        self.pr_inst_amt = PriceInput(self.db)
        self.cb_down_term_mode = QComboBox()
        self.cb_down_term_mode.setLayoutDirection(Qt.RightToLeft)
        self.cb_down_term_mode.addItem("بدون پیش‌پرداخت الزامی", "none")
        self.cb_down_term_mode.addItem("مبلغ ثابت قراردادی", "fixed")
        self.cb_down_term_mode.addItem("درصد قراردادی از کل بخش", "pct")
        self.pr_down_req_fixed = PriceInput(self.db)
        self.sp_down_req_pct = QSpinBox()
        self.sp_down_req_pct.setRange(0, 100)
        self.sp_down_req_pct.setSuffix("%")
        self.pr_inst_down = PriceInput(self.db)
        self.pr_inst_down.set_value(0)
        self.vc_inst_down = VarianceClassificationControl(
            db=self.db,
            context=pricing_domain.CONTEXT_PURCHASE if self.is_purchase else pricing_domain.CONTEXT_CUSTOMER,
            scope="total",
            is_settlement_field=True,
            default_below=pricing_domain.VAR_PARTIAL_DEBT,
            parent=self,
        )
        self.sp_inst_count = QSpinBox()
        self.sp_inst_count.setRange(1, 60)
        self.sp_inst_count.setValue(max(1, int(installment_count or 4)))
        self.sp_inst_interval = QSpinBox()
        self.sp_inst_interval.setRange(1, 365)
        self.sp_inst_interval.setValue(max(1, int(installment_interval or 30)))
        self.dt_inst_start = JalaliDateEdit(default_today=True, parent=self)
        if installment_start:
            self.dt_inst_start.set_date(installment_start)
        self.chk_first_paid = QCheckBox(
            "قسط اول هنگام ثبت پرداخت شد" if self.is_purchase else "قسط اول هنگام ثبت دریافت شد"
        )
        self.chk_first_paid.setChecked(bool(first_installment_paid))
        self.lbl_inst_preview = QLabel("")
        self.lbl_inst_preview.setWordWrap(True)
        self.btn_inst_match_rem = QPushButton("معادل مانده")
        self.btn_inst_match_rem.setObjectName("btnSecondary")
        self.btn_inst_match_rem.clicked.connect(lambda: self._fill_remaining_into(self.pr_inst_amt))
        self.btn_add_inst = QPushButton("➕ افزودن برنامه اقساطی")
        self.btn_add_inst.clicked.connect(self._add_installment_component)

        inst_g.addWidget(QLabel("مبلغ کل بخش اقساطی:"), 0, 0)
        amt_i_wrap = QHBoxLayout()
        amt_i_wrap.addWidget(self.pr_inst_amt, 1)
        amt_i_wrap.addWidget(self.btn_inst_match_rem)
        inst_g.addLayout(amt_i_wrap, 0, 1)
        inst_g.addWidget(QLabel("مبنای قرارداد پیش‌پرداخت:"), 0, 2)
        down_term_wrap = QHBoxLayout()
        down_term_wrap.addWidget(self.cb_down_term_mode, 1)
        down_term_wrap.addWidget(self.pr_down_req_fixed, 1)
        down_term_wrap.addWidget(self.sp_down_req_pct)
        inst_g.addLayout(down_term_wrap, 0, 3)
        inst_g.addWidget(QLabel("مبلغ پیش‌پرداخت نقدی:"), 1, 0)
        inst_g.addWidget(self.pr_inst_down, 1, 1)
        inst_g.addWidget(self.vc_inst_down, 1, 2, 1, 2)
        inst_g.addWidget(QLabel("تعداد اقساط:"), 2, 0)
        inst_g.addWidget(self.sp_inst_count, 2, 1)
        inst_g.addWidget(QLabel("فاصله اقساط (روز):"), 2, 2)
        inst_g.addWidget(self.sp_inst_interval, 2, 3)
        inst_g.addWidget(QLabel("سررسید قسط اول:"), 3, 0)
        inst_g.addWidget(self.dt_inst_start, 3, 1)
        inst_g.addWidget(self.chk_first_paid, 3, 2, 1, 2)
        inst_g.addWidget(self.lbl_inst_preview, 4, 0, 1, 3)
        inst_g.addWidget(self.btn_add_inst, 4, 3)

        def _sync_down_term_widgets(*_):
            mode_d = self.cb_down_term_mode.currentData() or "none"
            self.pr_down_req_fixed.setVisible(mode_d == "fixed")
            self.sp_down_req_pct.setVisible(mode_d == "pct")
            self._update_inst_preview()

        self.cb_down_term_mode.currentIndexChanged.connect(_sync_down_term_widgets)
        self.pr_down_req_fixed.valueChanged.connect(self._update_inst_preview)
        self.sp_down_req_pct.valueChanged.connect(self._update_inst_preview)
        self.pr_inst_down.valueChanged.connect(self._update_inst_preview)
        self.pr_inst_amt.valueChanged.connect(self._update_inst_preview)
        _sync_down_term_widgets()
        self.comp_tabs.addTab(tab_inst, "اقساطی (تکی یا ترکیبی)")

        body_l.addWidget(self.comp_tabs)

        # Active Components Table
        gb_list = QGroupBox("مؤلفه‌های پرداخت ثبت‌شده در این سند")
        list_v = QVBoxLayout(gb_list)
        self.tbl_components = QTableWidget(0, 7)
        self.tbl_components.setHorizontalHeaderLabels(
            ["ردیف", "روش", "مبلغ (تومان)", "قطعی / تسویه شده", "سررسید و مشخصات", "وضعیت / زمان‌بندی", "عملیات"]
        )
        self.tbl_components.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.tbl_components.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.tbl_components.setMinimumHeight(180)
        self.tbl_components.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl_components.setSelectionBehavior(QAbstractItemView.SelectRows)
        list_v.addWidget(self.tbl_components)
        body_l.addWidget(gb_list)

        if self._events_history:
            settled_hist = sum(
                int(e.get("amount") or 0) * int(e.get("affects_settled") or 0)
                for e in self._events_history
            )
            lbl_hist = QLabel(
                f"تاریخچه ثبت‌شده این سند: {len(self._events_history)} رویداد | خالص تسویه قطعی قبلی: {max(0, settled_hist):,} تومان"
            )
            lbl_hist.setWordWrap(True)
            lbl_hist.setStyleSheet("padding: 4px 8px; opacity: 0.9;")
            body_l.addWidget(lbl_hist)

        # Excess Credit / Open Balance Controls & Validation Warning
        opts_row = QHBoxLayout()
        self.chk_allow_excess = QCheckBox("تأیید ثبت مازاد پرداخت به‌عنوان بستانکاری / طلب")
        self.chk_allow_excess.setChecked(bool(allow_excess_credit))
        self.chk_allow_open_balance = QCheckBox("باقی‌ماندن کسری تخصیص به صورت بدهی / نسیه باز")
        self.chk_allow_open_balance.setChecked(True)
        opts_row.addWidget(self.chk_allow_excess)
        opts_row.addWidget(self.chk_allow_open_balance)
        body_l.addLayout(opts_row)

        self.lbl_validation_msg = QLabel("")
        self.lbl_validation_msg.setWordWrap(True)
        self.lbl_validation_msg.setAlignment(Qt.AlignCenter)
        body_l.addWidget(self.lbl_validation_msg)

        scroll.setWidget(body_w)
        outer.addWidget(scroll, 1)

        # Live Summary + Action Buttons
        self.lbl_live_summary = QLabel("")
        self.lbl_live_summary.setAlignment(Qt.AlignCenter)
        self.lbl_live_summary.setWordWrap(True)
        self.lbl_live_summary.setStyleSheet("font-weight: bold; padding: 6px;")
        outer.addWidget(self.lbl_live_summary)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.button(QDialogButtonBox.Ok).setText("تأیید و اعمال")
        btns.button(QDialogButtonBox.Cancel).setText("انصراف")
        btns.setCenterButtons(True)
        btns.accepted.connect(self._on_accept_clicked)
        btns.rejected.connect(self.reject)
        outer.addWidget(btns)

        # Signal wiring
        self.sp_inst_count.valueChanged.connect(self._update_inst_preview)
        self.sp_inst_interval.valueChanged.connect(self._update_inst_preview)
        self.dt_inst_start.dateChanged.connect(self._update_inst_preview)
        self.chk_first_paid.toggled.connect(self._update_inst_preview)
        self.chk_allow_excess.toggled.connect(self._refresh_summary)
        self.chk_allow_open_balance.toggled.connect(self._refresh_summary)

        self._sync_cash_mode_ui()
        self._refresh_components_table()
        self._prefill_builder_amounts()
        self._update_inst_preview()
        self._refresh_summary()
        apply_dialog_theme(self, parent=parent, db=self.db)

    def _bootstrap_initial_components(
        self,
        *,
        components,
        settlement_status: str,
        settlement_subtype: str,
        paid_amount: int,
        check_due_date: str,
        check_status: str,
        installment_count: int,
        installment_interval: int,
        installment_start: str,
        first_installment_paid: bool,
        checks_list,
        split_breakdown,
    ) -> list[dict]:
        if components:
            return [
                settlement_domain.PaymentComponent.from_dict(c).to_dict()
                for c in components
                if isinstance(c, dict) and int(c.get("amount") or 0) > 0
            ]
        out: list[dict] = []
        tot = self.total_amount
        paid_val = max(0, int(paid_amount or 0))
        st_norm = settlement_domain.normalize_settlement_status_label(settlement_status)
        sub_txt = str(settlement_subtype or "")
        sb = dict(split_breakdown or {})

        if sb:
            c_amt = max(0, int(sb.get("cash") or 0))
            chk_amt = max(0, int(sb.get("check") or 0))
            inst_amt = max(0, int(sb.get("installment") or 0))
            if c_amt > 0:
                out.append(
                    settlement_domain.PaymentComponent(
                        method=settlement_domain.METHOD_CASH,
                        amount=c_amt,
                        paid_amount=c_amt,
                        status="settled",
                        is_immediate=True,
                        direction=self._direction,
                        counterparty=self.counterparty,
                    ).to_dict()
                )
            for chk in (checks_list or []):
                amt_k = max(0, int(chk.get("amount") or 0))
                if amt_k > 0:
                    cst = settlement_domain.normalize_check_status_code(chk.get("status"))
                    out.append(
                        settlement_domain.PaymentComponent(
                            method=settlement_domain.METHOD_CHECK,
                            amount=amt_k,
                            paid_amount=amt_k if cst == "cleared" else 0,
                            due_date=settlement_domain.format_gregorian_date_str(chk.get("due_date") or check_due_date),
                            status=cst,
                            is_immediate=False,
                            reference=str(chk.get("reference") or chk.get("check_number") or ""),
                            direction=self._direction,
                            counterparty=self.counterparty,
                            note=str(chk.get("note") or chk.get("notes") or ""),
                        ).to_dict()
                    )
            if chk_amt > 0 and not (checks_list or []):
                cst = settlement_domain.normalize_check_status_code(check_status)
                out.append(
                    settlement_domain.PaymentComponent(
                        method=settlement_domain.METHOD_CHECK,
                        amount=chk_amt,
                        paid_amount=chk_amt if cst == "cleared" else 0,
                        due_date=settlement_domain.format_gregorian_date_str(check_due_date),
                        status=cst,
                        is_immediate=False,
                        direction=self._direction,
                        counterparty=self.counterparty,
                    ).to_dict()
                )
            if inst_amt > 0:
                sched = settlement_domain.build_installment_schedule_exact(
                    inst_amt,
                    max(1, int(installment_count or 4)),
                    installment_start,
                    max(1, int(installment_interval or 30)),
                    down_payment=0,
                    first_paid=bool(first_installment_paid),
                )
                out.append(
                    settlement_domain.PaymentComponent(
                        method=settlement_domain.METHOD_INSTALLMENT,
                        amount=inst_amt,
                        paid_amount=sum(int(s.get("paid_amount") or 0) for s in sched["slots"]),
                        due_date=sched["first_due_date"],
                        is_immediate=False,
                        direction=self._direction,
                        counterparty=self.counterparty,
                        installment_count=sched["count"],
                        interval_days=sched["interval_days"],
                        down_payment=0,
                        first_paid=bool(first_installment_paid),
                        slots=sched["slots"],
                    ).to_dict()
                )
            return out

        if checks_list:
            for chk in checks_list:
                amt_k = max(0, int(chk.get("amount") or 0))
                if amt_k > 0:
                    cst = settlement_domain.normalize_check_status_code(chk.get("status"))
                    out.append(
                        settlement_domain.PaymentComponent(
                            method=settlement_domain.METHOD_CHECK,
                            amount=amt_k,
                            paid_amount=amt_k if cst == "cleared" else 0,
                            due_date=settlement_domain.format_gregorian_date_str(chk.get("due_date") or check_due_date),
                            status=cst,
                            is_immediate=False,
                            reference=str(chk.get("reference") or chk.get("check_number") or ""),
                            direction=self._direction,
                            counterparty=self.counterparty,
                            note=str(chk.get("note") or chk.get("notes") or ""),
                        ).to_dict()
                    )
            return out

        if "چک" in sub_txt and tot > 0:
            cst = settlement_domain.normalize_check_status_code(check_status)
            out.append(
                settlement_domain.PaymentComponent(
                    method=settlement_domain.METHOD_CHECK,
                    amount=tot,
                    paid_amount=tot if cst == "cleared" else 0,
                    due_date=settlement_domain.format_gregorian_date_str(check_due_date),
                    status=cst,
                    is_immediate=False,
                    direction=self._direction,
                    counterparty=self.counterparty,
                ).to_dict()
            )
            return out

        if ("اقساط" in sub_txt or "اقساط" in str(settlement_status or "")) and tot > 0:
            sched = settlement_domain.build_installment_schedule_exact(
                tot,
                max(1, int(installment_count or 4)),
                installment_start,
                max(1, int(installment_interval or 30)),
                down_payment=min(tot, paid_val),
                first_paid=bool(first_installment_paid),
            )
            out.append(
                settlement_domain.PaymentComponent(
                    method=settlement_domain.METHOD_INSTALLMENT,
                    amount=tot,
                    paid_amount=sched["down_payment"] + sum(int(s.get("paid_amount") or 0) for s in sched["slots"]),
                    due_date=sched["first_due_date"],
                    is_immediate=False,
                    direction=self._direction,
                    counterparty=self.counterparty,
                    installment_count=sched["count"],
                    interval_days=sched["interval_days"],
                    down_payment=sched["down_payment"],
                    first_paid=bool(first_installment_paid),
                    slots=sched["slots"],
                ).to_dict()
            )
            return out

        if st_norm == settlement_domain.PROGRESS_SETTLED and tot > 0:
            eff_c = paid_val if paid_val > 0 else tot
            out.append(
                settlement_domain.PaymentComponent(
                    method=settlement_domain.METHOD_CASH,
                    amount=eff_c,
                    paid_amount=eff_c,
                    status="settled",
                    is_immediate=True,
                    direction=self._direction,
                    counterparty=self.counterparty,
                ).to_dict()
            )
        elif paid_val > 0:
            out.append(
                settlement_domain.PaymentComponent(
                    method=settlement_domain.METHOD_CASH,
                    amount=paid_val,
                    paid_amount=paid_val,
                    status="settled",
                    is_immediate=True,
                    direction=self._direction,
                    counterparty=self.counterparty,
                ).to_dict()
            )
        return out

    def _current_allocated_total(self) -> int:
        tot = 0
        for c in self._components:
            m = c.get("method")
            st = str(c.get("status") or "").strip().lower()
            if m == settlement_domain.METHOD_CASH and st in ("cancelled", "failed"):
                continue
            if m == settlement_domain.METHOD_CHECK and settlement_domain.normalize_check_status_code(st) == settlement_domain.CHECK_STATUS_BOUNCED:
                continue
            tot += max(0, int(c.get("amount") or 0))
        return tot

    def _remaining_unallocated(self) -> int:
        return max(0, self.total_amount - self._current_allocated_total())

    def _fill_remaining_into(self, price_input: PriceInput):
        price_input.set_value(self._remaining_unallocated())

    def _prefill_builder_amounts(self):
        rem = self._remaining_unallocated()
        self.pr_cash_amt.set_value(rem)
        self.pr_chk_amt.set_value(rem)
        self.pr_inst_amt.set_value(rem)

    def _sync_cash_mode_ui(self, *_):
        is_sched = (self.cb_cash_mode.currentData() or "immediate") == "scheduled"
        self.dt_cash_due.setEnabled(is_sched)

    def _preset_full_immediate_cash(self):
        self._components = []
        if self.total_amount > 0:
            self._components.append(
                settlement_domain.PaymentComponent(
                    method=settlement_domain.METHOD_CASH,
                    amount=self.total_amount,
                    paid_amount=self.total_amount,
                    status="settled",
                    is_immediate=True,
                    direction=self._direction,
                    counterparty=self.counterparty,
                ).to_dict()
            )
        self._refresh_components_table()
        self._prefill_builder_amounts()
        self._refresh_summary()

    def _preset_full_unsettled(self):
        self._components = []
        self._refresh_components_table()
        self._prefill_builder_amounts()
        self._refresh_summary()

    def _clear_all_components(self):
        self._components = []
        self._refresh_components_table()
        self._prefill_builder_amounts()
        self._refresh_summary()

    def _add_cash_component(self):
        amt = self.pr_cash_amt.get_value()
        if amt <= 0:
            QMessageBox.warning(self, "مبلغ نامعتبر", "مبلغ مؤلفه نقدی باید بزرگ‌تر از صفر باشد.")
            return
        is_sched = (self.cb_cash_mode.currentData() or "immediate") == "scheduled"
        due_g = settlement_domain.format_gregorian_date_str(self.dt_cash_due.get_date()) if is_sched else ""
        if is_sched and not due_g:
            QMessageBox.warning(self, "تاریخ نامعتبر", "برای پرداخت نقدی زمان‌بندی‌شده، تاریخ سررسید معتبر وارد کنید.")
            return
        comp = settlement_domain.PaymentComponent(
            method=settlement_domain.METHOD_CASH,
            amount=amt,
            paid_amount=0 if is_sched else amt,
            due_date=due_g,
            status="scheduled" if is_sched else "settled",
            is_immediate=not is_sched,
            reference=self.ed_cash_ref.text().strip(),
            counterparty=self.counterparty,
            direction=self._direction,
            note=self.ed_cash_note.text().strip(),
        ).to_dict()
        self._components.append(comp)
        self.ed_cash_ref.clear()
        self.ed_cash_note.clear()
        self._refresh_components_table()
        self._prefill_builder_amounts()
        self._refresh_summary()

    def _add_check_component(self):
        amt = self.pr_chk_amt.get_value()
        if amt <= 0:
            QMessageBox.warning(self, "مبلغ نامعتبر", "مبلغ چک باید بزرگ‌تر از صفر باشد.")
            return
        due_g = settlement_domain.format_gregorian_date_str(self.dt_chk_due.get_date())
        if not due_g:
            QMessageBox.warning(self, "تاریخ نامعتبر", "تاریخ سررسید چک معتبر نیست.")
            return
        cst = settlement_domain.normalize_check_status_code(self.cb_chk_status.currentData() or "pending")
        comp = settlement_domain.PaymentComponent(
            method=settlement_domain.METHOD_CHECK,
            amount=amt,
            paid_amount=amt if cst == "cleared" else 0,
            due_date=due_g,
            status=cst,
            is_immediate=False,
            reference=self.ed_chk_num.text().strip(),
            counterparty=self.counterparty,
            direction=self._direction,
            note=self.ed_chk_note.text().strip(),
        ).to_dict()
        self._components.append(comp)
        self.ed_chk_num.clear()
        self.ed_chk_note.clear()
        self._refresh_components_table()
        self._prefill_builder_amounts()
        self._refresh_summary()

    def _add_installment_component(self):
        amt = self.pr_inst_amt.get_value()
        if amt <= 0:
            QMessageBox.warning(self, "مبلغ نامعتبر", "مبلغ کل برنامه اقساط باید بزرگ‌تر از صفر باشد.")
            return
        down_p = self.pr_inst_down.get_value()
        if down_p > amt:
            QMessageBox.warning(self, "پیش‌پرداخت نامعتبر", "پیش‌پرداخت نمی‌تواند از مبلغ کل این بخش بیشتر باشد.")
            return
        due_g = settlement_domain.format_gregorian_date_str(self.dt_inst_start.get_date())
        if not due_g:
            QMessageBox.warning(self, "تاریخ نامعتبر", "تاریخ شروع اقساط معتبر نیست.")
            return
        sched = settlement_domain.build_installment_schedule_exact(
            amt,
            int(self.sp_inst_count.value()),
            due_g,
            int(self.sp_inst_interval.value()),
            down_payment=down_p,
            first_paid=bool(self.chk_first_paid.isChecked()),
        )
        paid_now = down_p + sum(int(s.get("paid_amount") or 0) for s in sched["slots"])
        down_term_mode = str(self.cb_down_term_mode.currentData() or "none")
        req_down = self._compute_required_down_payment_for_builder(amt)
        down_term_val = (
            self.pr_down_req_fixed.get_value() if down_term_mode == "fixed"
            else (int(self.sp_down_req_pct.value()) if down_term_mode == "pct" else 0)
        )
        down_vc = None
        if req_down > 0:
            down_vc = self.vc_inst_down.set_comparison(down_p, req_down)
        comp = settlement_domain.PaymentComponent(
            method=settlement_domain.METHOD_INSTALLMENT,
            amount=amt,
            paid_amount=paid_now,
            due_date=sched["first_due_date"],
            is_immediate=False,
            counterparty=self.counterparty,
            direction=self._direction,
            installment_count=sched["count"],
            interval_days=sched["interval_days"],
            down_payment=down_p,
            first_paid=bool(self.chk_first_paid.isChecked()),
            slots=sched["slots"],
        ).to_dict()
        comp["required_down_payment"] = req_down
        comp["down_payment_term_mode"] = down_term_mode
        comp["down_payment_term_value"] = down_term_val
        comp["down_payment_variance_choice"] = down_vc.selected_classification if down_vc else ""
        self._components.append(comp)
        self.pr_inst_down.set_value(0)
        self._refresh_components_table()
        self._prefill_builder_amounts()
        self._refresh_summary()

    def _remove_component_at(self, idx: int):
        if 0 <= idx < len(self._components):
            self._components.pop(idx)
            self._refresh_components_table()
            self._prefill_builder_amounts()
            self._refresh_summary()

    def _reallocate_remaining_only(self):
        """Preserve finalized/settled components and reset unpaid pending items so user can switch method cleanly."""
        kept_comps, _ = settlement_domain.reallocate_remaining_obligation(
            self.total_amount,
            self._components,
            self._events_history,
            [],
            direction=self._direction,
            counterparty=self.counterparty,
            allow_excess_credit=True,
            allow_under_allocation=True,
        )
        self._components = kept_comps
        self._refresh_components_table()
        self._prefill_builder_amounts()
        self._refresh_summary()

    def _compute_required_down_payment_for_builder(self, amt: int) -> int:
        mode_d = str(self.cb_down_term_mode.currentData() or "none")
        if mode_d == "fixed":
            return pricing_domain.compute_required_down_payment(amt, fixed_required_amount=self.pr_down_req_fixed.get_value())
        if mode_d == "pct":
            return pricing_domain.compute_required_down_payment(amt, required_pct=int(self.sp_down_req_pct.value()))
        return 0

    def _update_inst_preview(self, *_):
        amt = self.pr_inst_amt.get_value()
        down_entered = self.pr_inst_down.get_value()
        down = min(amt, down_entered)
        req_down = self._compute_required_down_payment_for_builder(amt)
        if req_down > 0:
            self.vc_inst_down.set_comparison(down_entered, req_down)
        else:
            self.vc_inst_down.set_comparison(0, 0)
        financed = max(0, amt - down)
        cnt = max(1, int(self.sp_inst_count.value()))
        base_a, extra_a = divmod(financed, cnt)
        req_txt = f"پیش‌پرداخت قراردادی: {req_down:,} ت | " if req_down > 0 else ""
        self.lbl_inst_preview.setText(
            f"{req_txt}تقسیط پس از پیش‌پرداخت: {financed:,} ت | {cnt} قسط × {base_a:,} ت"
            + (f" (قسط آخر: {base_a + extra_a:,} ت)" if extra_a else "")
        )

    def _style_badge(self, label: QLabel, text: str, status_key: str | None = None):
        label.setText(text)
        spec = settlement_domain.get_status_color_spec(status_key or text, dark_mode=self._dark_mode)
        if spec:
            label.setStyleSheet(
                f"font-weight: bold; padding: 5px 8px; border-radius: 6px; "
                f"color: {spec['fg']}; background-color: {spec['bg']}; border: 1px solid {spec['border']};"
            )
        else:
            label.setStyleSheet("padding: 5px 8px; border-radius: 6px;")

    def _refresh_components_table(self):
        self.tbl_components.setRowCount(len(self._components))
        for r, comp in enumerate(self._components):
            m = comp.get("method")
            amt = int(comp.get("amount") or 0)
            paid_c = int(comp.get("paid_amount") or 0)
            due_str = str(comp.get("due_date") or "")
            if m == settlement_domain.METHOD_CASH:
                m_lbl = "نقدی فوری" if comp.get("is_immediate") else "نقدی زمان‌بندی‌شده"
                det = due_str if not comp.get("is_immediate") else (comp.get("reference") or "پرداخت نقدی قطعی")
                if comp.get("is_immediate"):
                    st_txt = settlement_domain.PROGRESS_SETTLED
                else:
                    st_txt = settlement_domain.evaluate_due_timing(due_str, eval_time=self.eval_time) or settlement_domain.TIMING_PENDING_PAY
            elif m == settlement_domain.METHOD_CHECK:
                m_lbl = "چکی"
                ref = f"شماره: {comp.get('reference')} | " if comp.get("reference") else ""
                det = f"{ref}سررسید: {due_str or '-'}"
                c_st = settlement_domain.normalize_check_status_code(comp.get("status"))
                if c_st == "cleared":
                    st_txt = settlement_domain.CHECK_LABEL_CLEARED
                elif c_st == "bounced":
                    st_txt = settlement_domain.CHECK_LABEL_BOUNCED
                else:
                    t_chk = settlement_domain.evaluate_due_timing(due_str, eval_time=self.eval_time, is_check=True)
                    st_txt = t_chk or settlement_domain.CHECK_LABEL_PENDING
            else:
                m_lbl = "اقساطی"
                det = f"{comp.get('installment_count', 1)} قسط هر {comp.get('interval_days', 30)} روز از {due_str or '-'}"
                if int(comp.get("down_payment") or 0) > 0:
                    det += f" | پیش‌پرداخت: {int(comp.get('down_payment')):,}"
                st_txt = (
                    settlement_domain.PROGRESS_SETTLED if paid_c >= amt
                    else (settlement_domain.PROGRESS_PARTIAL if paid_c > 0 else (settlement_domain.evaluate_due_timing(due_str, eval_time=self.eval_time) or settlement_domain.TIMING_PENDING_PAY))
                )

            self.tbl_components.setItem(r, 0, QTableWidgetItem(str(r + 1)))
            self.tbl_components.setItem(r, 1, QTableWidgetItem(m_lbl))
            self.tbl_components.setItem(r, 2, QTableWidgetItem(f"{amt:,}"))
            self.tbl_components.setItem(r, 3, QTableWidgetItem(f"{paid_c:,}"))
            self.tbl_components.setItem(r, 4, QTableWidgetItem(det))

            st_item = QTableWidgetItem(st_txt)
            spec = settlement_domain.get_status_color_spec(st_txt, dark_mode=self._dark_mode)
            if spec:
                st_item.setForeground(QColor(spec["fg"]))
                st_item.setBackground(QColor(spec["bg"]))
            self.tbl_components.setItem(r, 5, st_item)

            btn_del = QPushButton("حذف")
            btn_del.setObjectName("btnSecondary")
            btn_del.clicked.connect(lambda _chk=False, idx=r: self._remove_component_at(idx))
            self.tbl_components.setCellWidget(r, 6, btn_del)

    def _current_evaluation(self) -> settlement_domain.SettlementEvaluation:
        return settlement_domain.evaluate_settlement(
            self.total_amount,
            self._components,
            self._events_history if self._events_history else None,
            eval_time=self.eval_time,
            direction=self._direction,
            dark_mode=self._dark_mode,
        )

    def _refresh_summary(self, *_):
        ev = self._current_evaluation()
        alloc = self._current_allocated_total()
        diff = alloc - self.total_amount

        self._style_badge(self.lbl_progress_badge, f"پیشرفت: {ev.progress_state}", ev.progress_state)
        t_lbl = ev.timing_state if ev.timing_state else "زمان‌بندی: تکمیل / بدون سررسید"
        self._style_badge(self.lbl_timing_badge, f"زمان‌بندی: {ev.timing_state}" if ev.timing_state else t_lbl, ev.timing_state or None)
        self.lbl_allocated_kpi.setText(f"جمع مؤلفه‌ها: {alloc:,} ت")
        self.lbl_settled_kpi.setText(f"پرداخت قطعی: {ev.settled_paid:,} ت")
        self.lbl_remaining_kpi.setText(
            f"بستانکاری/مازاد: {ev.overpaid_credit:,} ت" if ev.overpaid_credit > 0 else f"مانده/بدهی: {ev.unpaid_balance:,} ت"
        )

        if diff > 0 and not self.chk_allow_excess.isChecked():
            self.lbl_validation_msg.setText(
                f"هشدار: جمع مؤلفه‌ها ({alloc:,} ت) از مبلغ کل سند ({self.total_amount:,} ت) به اندازه {diff:,} ت بیشتر است. برای ثبت مازاد، گزینه تأیید بستانکاری را فعال کنید."
            )
            spec = settlement_domain.get_status_color_spec(settlement_domain.PROGRESS_PARTIAL, dark_mode=self._dark_mode)
            if spec:
                self.lbl_validation_msg.setStyleSheet(f"font-weight: bold; color: {spec['fg']};")
        elif diff < 0 and not self.chk_allow_open_balance.isChecked():
            self.lbl_validation_msg.setText(
                f"جمع مؤلفه‌ها ({alloc:,} ت) باید دقیقاً برابر مبلغ سند ({self.total_amount:,} ت) باشد (کسری: {-diff:,} ت)."
            )
            spec = settlement_domain.get_status_color_spec(settlement_domain.PROGRESS_UNSETTLED, dark_mode=self._dark_mode)
            if spec:
                self.lbl_validation_msg.setStyleSheet(f"font-weight: bold; color: {spec['fg']};")
        else:
            extra_notes = []
            if ev.pending_check_amount > 0:
                extra_notes.append(f"چک در انتظار وصول: {ev.pending_check_amount:,} ت (تسویه قطعی محسوب نمی‌شود)")
            if ev.bounced_check_amount > 0:
                extra_notes.append(f"چک برگشتی: {ev.bounced_check_amount:,} ت")
            self.lbl_validation_msg.setText(" | ".join(extra_notes))
            self.lbl_validation_msg.setStyleSheet("")

        self.lbl_live_summary.setText(
            f"{ev.combined_state} | روش: {ev.payment_method_label} | قطعی: {ev.settled_paid:,} ت | مانده تعهد: {ev.unpaid_balance:,} ت"
        )

    def _on_accept_clicked(self):
        alloc = self._current_allocated_total()
        if self.total_amount > 0:
            if alloc > self.total_amount and not self.chk_allow_excess.isChecked():
                QMessageBox.warning(
                    self,
                    "مازاد پرداخت تأییدنشده",
                    f"جمع مؤلفه‌ها ({alloc:,} ت) از مبلغ کل سند ({self.total_amount:,} ت) بیشتر است.\n"
                    "مبلغ مؤلفه‌ها را اصلاح کنید یا گزینه تأیید ثبت مازاد به‌عنوان بستانکاری را فعال کنید.",
                )
                return
            if alloc < self.total_amount and not self.chk_allow_open_balance.isChecked():
                QMessageBox.warning(
                    self,
                    "مغایرت جمع مؤلفه‌ها",
                    f"جمع مؤلفه‌ها ({alloc:,} ت) باید برابر مبلغ کل سند ({self.total_amount:,} ت) باشد.",
                )
                return
        self.accept()

    def get_result(self) -> dict:
        ev = self._current_evaluation()
        checks_out = [
            {
                "component_id": c.get("component_id"),
                "due_date": c.get("due_date") or "",
                "amount": int(c.get("amount") or 0),
                "status": c.get("status") or "pending",
                "status_label": settlement_domain.check_status_to_label(c.get("status")),
                "reference": c.get("reference") or "",
                "note": c.get("note") or "",
            }
            for c in self._components
            if c.get("method") == settlement_domain.METHOD_CHECK
        ]
        inst_comps = [c for c in self._components if c.get("method") == settlement_domain.METHOD_INSTALLMENT]
        primary_inst = None
        if inst_comps:
            ic = inst_comps[0]
            primary_inst = {
                "down_payment": int(ic.get("down_payment") or 0),
                "required_down_payment": int(ic.get("required_down_payment") or 0),
                "down_payment_term_mode": str(ic.get("down_payment_term_mode") or "none"),
                "down_payment_term_value": int(ic.get("down_payment_term_value") or 0),
                "down_payment_variance_choice": str(ic.get("down_payment_variance_choice") or ""),
                "count": int(ic.get("installment_count") or 1),
                "interval_days": int(ic.get("interval_days") or 30),
                "start_due_date": str(ic.get("due_date") or ""),
                "first_installment_paid": bool(ic.get("first_paid", False)),
            }

        methods = {c.get("method") for c in self._components}
        split_breakdown = {
            m: sum(int(c.get("amount") or 0) for c in self._components if c.get("method") == m)
            for m in ("cash", "check", "installment")
        }
        if len(methods) > 1 or sum(1 for c in self._components if c.get("method") == "cash" and not c.get("is_immediate")) > 1:
            ptype = "mixed"
            m_labels = [
                settlement_domain.METHOD_LABELS[m]
                for m in ("cash", "check", "installment")
                if m in methods
            ]
            sub = f"ترکیبی ({' + '.join(m_labels)})" if m_labels else "ترکیبی"
        elif "installment" in methods:
            ptype = "installment"
            sub = f"{ev.progress_state} (اقساطی)" if ev.progress_state != settlement_domain.PROGRESS_SETTLED else "تسویه اقساطی"
        elif "check" in methods:
            ptype = "check"
            sub = f"{ev.progress_state} (چکی)" if ev.progress_state != settlement_domain.PROGRESS_SETTLED else "تسویه چکی"
        else:
            ptype = "cash" if ev.progress_state == settlement_domain.PROGRESS_SETTLED else "partial"
            sub = "تسویه نقدی" if ev.progress_state == settlement_domain.PROGRESS_SETTLED else ev.progress_state

        return {
            "settlement_status": ev.progress_state,
            "quick_choice": ev.quick_selector_value,
            "timing_state": ev.timing_state,
            "combined_state": ev.combined_state,
            "settlement_subtype": sub,
            "paid_amount": ev.settled_paid,
            "payment_type": ptype,
            "check_due_date": checks_out[0]["due_date"] if checks_out else "",
            "check_status": checks_out[0]["status"] if checks_out else "",
            "checks": checks_out,
            "installment_plan": primary_inst,
            "components": list(self._components),
            "split_breakdown": split_breakdown,
            "events": list(self._events_history),
            "evaluation": ev.to_dict(),
            "allow_excess_credit": bool(self.chk_allow_excess.isChecked()),
            "summary_text": self.lbl_live_summary.text(),
        }
