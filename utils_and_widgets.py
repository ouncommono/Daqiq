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
        pal.setColor(QPalette.Highlight, QColor("#2563eb"))
        pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    else:
        pal.setColor(QPalette.Window, QColor("#f8fafc"))
        pal.setColor(QPalette.WindowText, QColor("#0f172a"))
        pal.setColor(QPalette.Base, QColor("#ffffff"))
        pal.setColor(QPalette.AlternateBase, QColor("#f1f5f9"))
        pal.setColor(QPalette.Text, QColor("#0f172a"))
        pal.setColor(QPalette.Button, QColor("#e2e8f0"))
        pal.setColor(QPalette.ButtonText, QColor("#0f172a"))
        pal.setColor(QPalette.Highlight, QColor("#2563eb"))
        pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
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
    is_en = False
    try:
        from utils.i18n import get_active_language
        is_en = get_active_language() == "en"
        _dlg_dir = Qt.LeftToRight if is_en else Qt.RightToLeft
    except Exception:
        _dlg_dir = Qt.RightToLeft
    dialog.setLayoutDirection(_dlg_dir)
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
            subcontrol-position: {"top left; left: 12px;" if is_en else "top right; right: 12px;"}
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
            background-color: #2563eb;
            color: #ffffff;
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
            background-color: #0284c7;
            color: #ffffff;
            border: 1px solid #0369a1;
            border-radius: 6px;
            padding: 7px 16px;
            font-weight: bold;
            min-height: 26px;
        }}
        QPushButton:hover {{
            background-color: #0369a1;
        }}
        QPushButton#btnSuccess {{
            background-color: #059669;
            color: #ffffff;
            border: 1px solid #047857;
        }}
        QPushButton#btnSuccess:hover {{
            background-color: #047857;
        }}
        QPushButton#btnDanger {{
            background-color: #dc2626;
            color: #ffffff;
            border: 1px solid #b91c1c;
        }}
        QPushButton#btnDanger:hover {{
            background-color: #b91c1c;
        }}
        QPushButton#btnSecondary {{
            background-color: {sec_bg};
            color: {sec_fg};
            border: 1px solid {sec_border};
        }}
        QPushButton#btnSecondary:hover {{
            background-color: {sec_hover};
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
    add_calendar_days,
    convert_date,
    detect_date_calendar,
    from_gregorian_date,
    get_calendar_month_days,
    get_today_date,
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
        self._raw_typed = True
        cursor_pos = self.cursorPosition()
        digits_before = sum(1 for ch in normalize_digits(txt[:cursor_pos]) if ch.isdigit())
        clean = "".join(ch for ch in normalize_digits(txt) if ch.isdigit())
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
            was_blocked = self.signalsBlocked()
            self.blockSignals(True)
            self.setText(f"{val:,}")
            self.blockSignals(was_blocked)
            if not was_blocked:
                self.valueChanged.emit(val)

    def get_value(self) -> int:
        clean = "".join(ch for ch in normalize_digits(self.text()) if ch.isdigit())
        return int(clean) if clean else 0

    def set_value(self, amount: int):
        self._raw_typed = False
        was_blocked = self.signalsBlocked()
        self.blockSignals(True)
        self.setText(f"{int(amount):,}" if amount else "0")
        self.blockSignals(was_blocked)
        self.setToolTip(f"{int(amount):,} تومان" if amount else "0 تومان")
        if not was_blocked:
            self.valueChanged.emit(int(amount) if amount else 0)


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
        self.lineEdit().textEdited.connect(self._normalize_search)
        self.currentTextChanged.connect(lambda t: self.setToolTip(t))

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

_CALENDAR_YEAR_BOUNDS = {
    CALENDAR_JALALI: (1390, 1600),
    CALENDAR_HIJRI: (1403, 1613),
    CALENDAR_GREGORIAN: (2011, 2221),
}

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


class JalaliCalendarDialog(QDialog):
    """
    پنجره گرافیکی انتخاب تاریخ مطابق با تقویم فعال برنامه (شمسی / قمری / میلادی)
    """

    def __init__(self, initial_date_str, parent=None, cal_format=None):
        super().__init__(parent)
        self.cal_format = _resolve_ancestor_calendar(parent, cal_format)
        self.setWindowTitle(_CALENDAR_TITLES.get(self.cal_format, "انتخاب تاریخ"))
        try:
            from utils.i18n import get_active_language
            _cal_dir = Qt.LeftToRight if get_active_language() == "en" else Qt.RightToLeft
        except Exception:
            _cal_dir = Qt.RightToLeft
        self.setLayoutDirection(_cal_dir)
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

        y_min, y_max = _CALENDAR_YEAR_BOUNDS.get(self.cal_format, (1350, 1600))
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

        btn_today = QPushButton("برو به امروز")
        btn_today.setMinimumHeight(38)
        btn_today.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        btn_today.clicked.connect(self._go_today)

        lbl_y = QLabel("سال:")
        lbl_y.setStyleSheet("font-weight: bold; font-size: 14px;")
        lbl_m = QLabel("ماه:")
        lbl_m.setStyleSheet("font-weight: bold; font-size: 14px;")
        lbl_d = QLabel("روز:")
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
        today_str = get_today_date(self.cal_format)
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
            to_gregorian_date(year, month, day, self.cal_format)
        except (TypeError, ValueError):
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
            return
        y_min, y_max = _CALENDAR_YEAR_BOUNDS.get(self.cal_format, (1350, 1600))
        if not y_min <= year <= y_max:
            return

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
        y_min, y_max = _CALENDAR_YEAR_BOUNDS.get(self.cal_format, (1350, 1600))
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
        try:
            from utils.i18n import get_active_language
            _dt_dir = Qt.LeftToRight if get_active_language() == "en" else Qt.RightToLeft
        except Exception:
            _dt_dir = Qt.RightToLeft
        self.setLayoutDirection(_dt_dir)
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
            self.set_date(get_today_date(self.get_calendar_format()))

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
        self._explicit_calendar_format = target
        self._update_calendar_tooltip()
        if convert_existing:
            current = self.get_date()
            if current:
                detected = detect_date_calendar(current, fallback_cal=old_cal)
                self.set_date(convert_date(current, detected, target))

    def _clean_num(self, line_edit):
        txt = normalize_digits(line_edit.text())
        clean = "".join(c for c in txt if c.isdigit())
        if clean != line_edit.text():
            line_edit.blockSignals(True)
            line_edit.setText(clean)
            line_edit.blockSignals(False)
        return clean

    def _on_day_edited(self):
        c = self._clean_num(self.ed_day)
        if len(c) == 2:
            if int(c) > 31:
                self.ed_day.setText("31")
            self.ed_month.setFocus()
            self.ed_month.selectAll()
        self.dateChanged.emit(self.get_date())

    def _on_month_edited(self):
        c = self._clean_num(self.ed_month)
        if len(c) == 2:
            if int(c) > 12:
                self.ed_month.setText("12")
            self.ed_year.setFocus()
            self.ed_year.selectAll()
        self.dateChanged.emit(self.get_date())

    def _on_year_edited(self):
        self._clean_num(self.ed_year)
        self.dateChanged.emit(self.get_date())

    def _open_calendar(self):
        cal = self.get_calendar_format()
        self._update_calendar_tooltip()
        dlg = JalaliCalendarDialog(self.get_date(), self, cal_format=cal)
        if dlg.exec() == QDialog.Accepted:
            self.set_date(dlg.selected_date)

    def get_date(self) -> str:
        year = self.ed_year.text().strip()
        month = self.ed_month.text().strip()
        day = self.ed_day.text().strip()
        if not (year and month and day):
            return ""
        return f"{year.zfill(4)}/{month.zfill(2)}/{day.zfill(2)}"

    def set_date(self, date_str: str):
        raw = normalize_digits(str(date_str or "")).strip()
        if not raw:
            for editor in (self.ed_year, self.ed_month, self.ed_day):
                editor.clear()
            self.dateChanged.emit("")
            return
        try:
            parts = raw.split("/")
            if len(parts) != 3 or not all(part.strip() for part in parts):
                raise ValueError("Invalid Jalali date")
            self.ed_year.setText(parts[0].strip())
            self.ed_month.setText(parts[1].strip().zfill(2))
            self.ed_day.setText(parts[2].strip().zfill(2))
            self.dateChanged.emit(self.get_date())
        except (TypeError, ValueError):
            self.set_date("")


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
        try:
            from utils.i18n import get_active_language
            _sb_dir = Qt.LeftToRight if get_active_language() == "en" else Qt.RightToLeft
        except Exception:
            _sb_dir = Qt.RightToLeft
        self.setLayoutDirection(_sb_dir)
        self._pages: list[QWidget] = []
        self._titles: list[str] = []
        self._icons: list[str] = []
        self._labels: list[str] = []
        self._enabled: list[bool] = []
        self._tooltips: list[str] = []
        self._buttons: list[QPushButton] = []
        self._current_index: int = -1
        self._expanded: bool = False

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
        try:
            from utils.i18n import get_active_language, tr
            _sb_lang = get_active_language()
        except Exception:
            _sb_lang = "fa"
            def tr(t, lang=None):
                return t
        _sb_dir = Qt.LeftToRight if _sb_lang == "en" else Qt.RightToLeft
        self.setLayoutDirection(_sb_dir)
        self._sidebar_frame.setLayoutDirection(_sb_dir)
        self._nav_scroll.setLayoutDirection(_sb_dir)
        self._nav_container.setLayoutDirection(_sb_dir)
        for idx, btn in enumerate(self._buttons):
            icon_txt = self._icons[idx]
            label_txt = tr(self._labels[idx], lang=_sb_lang) if _sb_lang == "en" else self._labels[idx]
            tip_base = self._titles[idx]
            custom_tip = self._tooltips[idx]
            is_enabled = self._enabled[idx]
            is_active = idx == self._current_index
            btn.setProperty("navActive", "true" if is_active else "false")
            btn.setProperty("navLocked", "false" if is_enabled else "true")
            btn.setProperty("navExpanded", "true" if self._expanded else "false")
            btn.setLayoutDirection(_sb_dir)
            if self._expanded:
                lock_suffix = " 🔒" if not is_enabled else ""
                if _sb_lang == "en":
                    btn.setText(f"{icon_txt}  {label_txt}{lock_suffix}")
                else:
                    btn.setText(f"\u200f{icon_txt}\u200f  \u200f{label_txt}{lock_suffix}")
            else:
                btn.setText(icon_txt)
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

    def tabText(self, index: int) -> str:
        if 0 <= index < len(self._titles):
            return self._titles[index]
        return ""

    def setTabText(self, index: int, text: str):
        if 0 <= index < len(self._titles):
            self._titles[index] = str(text or "")
            ic, lb = self._split_icon_and_label(self._titles[index])
            self._icons[index] = ic
            self._labels[index] = lb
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
    """Dedicated Light/Dark-aware RTL pop-up for configuring settlement status, payment method(s), variance, and components."""

    def __init__(
        self,
        db,
        *,
        total_amount: int = 0,
        settlement_status: str = "تسویه شده",
        settlement_subtype: str = "نقدی",
        paid_amount: int = 0,
        cash_due_date: str = "",
        cash_finalized: bool = True,
        check_due_date: str = "",
        check_status: str = "pending",
        installment_count: int = 4,
        installment_interval: int = 30,
        installment_start: str = "",
        first_installment_paid: bool = True,
        checks_list: list | None = None,
        split_breakdown: dict | None = None,
        mixed_components: list | None = None,
        variance_choice: str = "",
        is_purchase: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.db = db
        self.total_amount = max(0, int(total_amount or 0))
        self.is_purchase = bool(is_purchase)
        try:
            from utils.i18n import get_active_language
            _st_dir = Qt.LeftToRight if get_active_language() == "en" else Qt.RightToLeft
        except Exception:
            _st_dir = Qt.RightToLeft
        self.setLayoutDirection(_st_dir)
        self.setWindowTitle("جزئیات تسویه و روش پرداخت")
        self.setMinimumWidth(680)
        self.setMinimumHeight(520)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        content_w = QWidget()
        body_v = QVBoxLayout(content_w)
        body_v.setContentsMargins(4, 4, 4, 4)
        body_v.setSpacing(10)
        scroll.setWidget(content_w)
        root.addWidget(scroll, 1)

        hdr = QLabel(f"مبلغ مرجع فاکتور: {self.total_amount:,} تومان")
        hdr.setAlignment(Qt.AlignCenter)
        hdr.setStyleSheet("font-weight: bold; font-size: 13px; padding: 6px;")
        body_v.addWidget(hdr)

        top_grid = QGridLayout()
        top_grid.setSpacing(8)
        self.cb_status = QComboBox()
        self.cb_status.addItems(["تسویه شده", "تسویه نشده"])
        st_clean = str(settlement_status or "تسویه شده").strip()
        if st_clean in ("تسویه‌نشده", "تسویه نشده"):
            self.cb_status.setCurrentIndex(1)
        else:
            self.cb_status.setCurrentIndex(0)

        self.cb_method = QComboBox()
        self.cb_method.addItems(["نقدی", "چکی", "اقساطی", "ترکیبی"])
        sub_clean = str(settlement_subtype or "نقدی").strip()
        if "ترکیب" in sub_clean or split_breakdown or mixed_components:
            sub_clean = "ترکیبی"
        elif "چک" in sub_clean:
            sub_clean = "چکی"
        elif "اقساط" in sub_clean:
            sub_clean = "اقساطی"
        else:
            sub_clean = "نقدی"
        idx_m = self.cb_method.findText(sub_clean)
        self.cb_method.setCurrentIndex(idx_m if idx_m >= 0 else 0)

        self.pr_paid = PriceInput(self.db)
        self.pr_paid.set_value(max(0, int(paid_amount or 0)))

        top_grid.addWidget(QLabel("وضعیت تسویه:"), 0, 0)
        top_grid.addWidget(self.cb_status, 0, 1)
        top_grid.addWidget(QLabel("روش پرداخت:"), 0, 2)
        top_grid.addWidget(self.cb_method, 0, 3)
        top_grid.addWidget(QLabel("مبلغ پرداخت‌شده (تومان):"), 1, 0)
        top_grid.addWidget(self.pr_paid, 1, 1)

        quick_wrap = QHBoxLayout()
        btn_full = QPushButton("تسویه کامل")
        btn_full.setObjectName("btnSecondary")
        btn_full.clicked.connect(lambda: self.pr_paid.set_value(self.total_amount))
        btn_half = QPushButton("۵۰٪")
        btn_half.setObjectName("btnSecondary")
        btn_half.clicked.connect(lambda: self.pr_paid.set_value(self.total_amount // 2))
        btn_zero = QPushButton("صفر")
        btn_zero.setObjectName("btnSecondary")
        btn_zero.clicked.connect(lambda: self.pr_paid.set_value(0))
        quick_wrap.addWidget(btn_full)
        quick_wrap.addWidget(btn_half)
        quick_wrap.addWidget(btn_zero)
        top_grid.addLayout(quick_wrap, 1, 2, 1, 2)

        # Hidden variance selector (REQ-02: revealed only when paid != total_amount)
        self.lbl_variance_choice = QLabel("تکلیف اختلاف مبلغ:")
        self.cb_variance_choice = QComboBox()
        self._initial_variance_choice = str(variance_choice or "").strip()
        top_grid.addWidget(self.lbl_variance_choice, 2, 0)
        top_grid.addWidget(self.cb_variance_choice, 2, 1, 1, 3)
        self.lbl_variance_choice.setVisible(False)
        self.cb_variance_choice.setVisible(False)
        body_v.addLayout(top_grid)

        # Cash panel (immediate vs future-dated cash, REQ-01 پ)
        self.gb_cash = QGroupBox("جزئیات پرداخت نقدی")
        cash_g = QHBoxLayout(self.gb_cash)
        self.chk_cash_future = QCheckBox("موعد پرداخت / وصول در تاریخ آینده")
        self.chk_cash_future.setChecked(bool(cash_due_date))
        self.dt_cash_due = JalaliDateEdit(default_today=True)
        if cash_due_date:
            self.dt_cash_due.set_date(cash_due_date)
        self.chk_cash_finalized = QCheckBox("نقدی نهایی / وصول‌شده")
        self.chk_cash_finalized.setChecked(bool(cash_finalized))
        cash_g.addWidget(self.chk_cash_future)
        cash_g.addWidget(QLabel("تاریخ موعد:"))
        cash_g.addWidget(self.dt_cash_due)
        cash_g.addWidget(self.chk_cash_finalized)
        body_v.addWidget(self.gb_cash)

        # Check panel (single + multi-check list, REQ-01 ت)
        self.gb_check = QGroupBox("جزئیات پرداخت چکی (تکی یا چندچکی)")
        chk_v = QVBoxLayout(self.gb_check)
        chk_top = QHBoxLayout()
        self.dt_chk_due = JalaliDateEdit(default_today=True)
        if check_due_date:
            self.dt_chk_due.set_date(check_due_date)
        self.cb_chk_status = QComboBox()
        for lbl_c, code_c in (("در انتظار وصول", "pending"), ("وصول شده", "cleared"), ("برگشت خورده", "bounced")):
            self.cb_chk_status.addItem(lbl_c, code_c)
        idx_cs = self.cb_chk_status.findData(check_status or "pending")
        if idx_cs >= 0:
            self.cb_chk_status.setCurrentIndex(idx_cs)
        self.pr_chk_add_amt = PriceInput(self.db)
        self.pr_chk_add_amt.set_value(max(0, self.total_amount - int(paid_amount or 0)) or self.total_amount)
        btn_add_chk = QPushButton("افزودن فقره چک")
        btn_add_chk.setObjectName("btnSecondary")
        btn_add_chk.clicked.connect(self._add_check_row)
        chk_top.addWidget(QLabel("سررسید:"))
        chk_top.addWidget(self.dt_chk_due)
        chk_top.addWidget(QLabel("وضعیت:"))
        chk_top.addWidget(self.cb_chk_status)
        chk_top.addWidget(QLabel("مبلغ چک:"))
        chk_top.addWidget(self.pr_chk_add_amt)
        chk_top.addWidget(btn_add_chk)
        chk_v.addLayout(chk_top)

        self.tbl_checks = QTableWidget(0, 3)
        self.tbl_checks.setHorizontalHeaderLabels(["سررسید چک", "مبلغ (تومان)", "وضعیت"])
        self.tbl_checks.setMaximumHeight(110)
        self.tbl_checks.horizontalHeader().setStretchLastSection(True)
        chk_v.addWidget(self.tbl_checks)
        chk_act = QHBoxLayout()
        btn_del_chk = QPushButton("حذف چک انتخاب‌شده")
        btn_del_chk.setObjectName("btnSecondary")
        btn_del_chk.clicked.connect(self._remove_selected_check_row)
        chk_act.addStretch(1)
        chk_act.addWidget(btn_del_chk)
        chk_v.addLayout(chk_act)
        self._checks_data = list(checks_list or [])
        self._refresh_checks_table()
        body_v.addWidget(self.gb_check)

        # Installment panel (REQ-01 ث)
        self.gb_inst = QGroupBox("برنامه اقساط")
        inst_g = QGridLayout(self.gb_inst)
        self.sp_inst_count = QSpinBox()
        self.sp_inst_count.setRange(1, 60)
        self.sp_inst_count.setValue(max(1, int(installment_count or 4)))
        self.sp_inst_interval = QSpinBox()
        self.sp_inst_interval.setRange(1, 365)
        self.sp_inst_interval.setValue(max(1, int(installment_interval or 30)))
        self.dt_inst_start = JalaliDateEdit(default_today=True)
        if installment_start:
            self.dt_inst_start.set_date(installment_start)
        self.chk_first_paid = QCheckBox(
            "قسط اول پرداخت شد" if self.is_purchase else "قسط اول دریافت شد"
        )
        self.chk_first_paid.setChecked(bool(first_installment_paid))
        self.lbl_inst_preview = QLabel("")
        self.lbl_inst_preview.setWordWrap(True)
        inst_g.addWidget(QLabel("تعداد اقساط:"), 0, 0)
        inst_g.addWidget(self.sp_inst_count, 0, 1)
        inst_g.addWidget(QLabel("فاصله (روز):"), 0, 2)
        inst_g.addWidget(self.sp_inst_interval, 0, 3)
        inst_g.addWidget(QLabel("شروع سررسید:"), 1, 0)
        inst_g.addWidget(self.dt_inst_start, 1, 1)
        inst_g.addWidget(self.chk_first_paid, 1, 2, 1, 2)
        inst_g.addWidget(self.lbl_inst_preview, 2, 0, 1, 4)
        body_v.addWidget(self.gb_inst)

        # Split / mixed payment panel (REQ-01 ج: multi-component builder + quick sums)
        self.gb_split = QGroupBox("پرداخت ترکیبی (افزودن اجزای نقدی / چکی / اقساطی)")
        sp_v = QVBoxLayout(self.gb_split)
        sp_g = QGridLayout()
        sb = dict(split_breakdown or {})
        self.pr_split_cash = PriceInput(self.db)
        self.pr_split_cash.set_value(int(sb.get("cash") or 0))
        self.pr_split_check = PriceInput(self.db)
        self.pr_split_check.set_value(int(sb.get("check") or 0))
        self.pr_split_inst = PriceInput(self.db)
        self.pr_split_inst.set_value(int(sb.get("installment") or 0))
        sp_g.addWidget(QLabel("سهم نقدی:"), 0, 0)
        sp_g.addWidget(self.pr_split_cash, 0, 1)
        sp_g.addWidget(QLabel("سهم چکی:"), 0, 2)
        sp_g.addWidget(self.pr_split_check, 0, 3)
        sp_g.addWidget(QLabel("سهم اقساطی:"), 1, 0)
        sp_g.addWidget(self.pr_split_inst, 1, 1)

        comp_row = QHBoxLayout()
        self.cb_comp_type = QComboBox()
        self.cb_comp_type.addItems(["نقدی", "چکی", "اقساطی"])
        self.pr_comp_amt = PriceInput(self.db)
        self.dt_comp_due = JalaliDateEdit(default_today=True)
        self.chk_comp_paid = QCheckBox("تسویه‌شده")
        self.chk_comp_paid.setChecked(True)
        btn_add_comp = QPushButton("افزودن جزء")
        btn_add_comp.setObjectName("btnSecondary")
        btn_add_comp.clicked.connect(self._add_mixed_component)
        comp_row.addWidget(self.cb_comp_type)
        comp_row.addWidget(self.pr_comp_amt)
        comp_row.addWidget(self.dt_comp_due)
        comp_row.addWidget(self.chk_comp_paid)
        comp_row.addWidget(btn_add_comp)
        sp_g.addLayout(comp_row, 2, 0, 1, 4)
        sp_v.addLayout(sp_g)

        self.tbl_mixed = QTableWidget(0, 4)
        self.tbl_mixed.setHorizontalHeaderLabels(["نوع", "مبلغ (تومان)", "سررسید", "وضعیت"])
        self.tbl_mixed.setMaximumHeight(105)
        self.tbl_mixed.horizontalHeader().setStretchLastSection(True)
        sp_v.addWidget(self.tbl_mixed)
        mix_act = QHBoxLayout()
        btn_mix_toggle = QPushButton("تغییر وضعیت")
        btn_mix_toggle.setObjectName("btnSecondary")
        btn_mix_toggle.clicked.connect(self._toggle_selected_mixed_component)
        btn_mix_up = QPushButton("بالا")
        btn_mix_up.setObjectName("btnSecondary")
        btn_mix_up.clicked.connect(lambda: self._move_selected_mixed_component(-1))
        btn_mix_dn = QPushButton("پایین")
        btn_mix_dn.setObjectName("btnSecondary")
        btn_mix_dn.clicked.connect(lambda: self._move_selected_mixed_component(1))
        btn_mix_del = QPushButton("حذف جزء")
        btn_mix_del.setObjectName("btnSecondary")
        btn_mix_del.clicked.connect(self._remove_selected_mixed_component)
        mix_act.addWidget(btn_mix_toggle)
        mix_act.addWidget(btn_mix_up)
        mix_act.addWidget(btn_mix_dn)
        mix_act.addWidget(btn_mix_del)
        mix_act.addStretch(1)
        sp_v.addLayout(mix_act)
        self._mixed_components = list(mixed_components or [])
        self._refresh_mixed_table()
        body_v.addWidget(self.gb_split)

        # Dedicated variance & status indicators (ZERO +/- signs, REQ-02 ث)
        self.lbl_live_summary = QLabel("")
        self.lbl_live_summary.setWordWrap(True)
        self.lbl_live_summary.setAlignment(Qt.AlignCenter)
        self.lbl_live_summary.setStyleSheet("font-weight: bold; padding: 6px;")
        root.addWidget(self.lbl_live_summary)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.button(QDialogButtonBox.Ok).setText("تأیید و اعمال")
        btns.button(QDialogButtonBox.Cancel).setText("انصراف")
        btns.setCenterButtons(True)
        btns.accepted.connect(self._on_accept_clicked)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

        self.cb_status.currentTextChanged.connect(self._sync_ui)
        self.cb_method.currentTextChanged.connect(self._sync_ui)
        self.chk_cash_future.toggled.connect(self._on_cash_future_toggled)
        self.chk_cash_finalized.toggled.connect(self._update_summary)
        self.pr_paid.valueChanged.connect(self._on_paid_changed)
        self.cb_variance_choice.currentTextChanged.connect(self._update_summary)
        self.sp_inst_count.valueChanged.connect(self._update_summary)
        self.sp_inst_interval.valueChanged.connect(self._update_summary)
        self.dt_inst_start.dateChanged.connect(self._update_summary)
        self.chk_first_paid.toggled.connect(self._update_summary)
        for p_w in (self.pr_split_cash, self.pr_split_check, self.pr_split_inst):
            p_w.valueChanged.connect(self._on_split_changed)

        self._sync_ui()
        apply_dialog_theme(self, parent=parent)

    def _on_cash_future_toggled(self, checked: bool):
        if checked:
            self.chk_cash_finalized.blockSignals(True)
            self.chk_cash_finalized.setChecked(False)
            self.chk_cash_finalized.blockSignals(False)
        self._sync_ui()

    def _on_accept_clicked(self):
        st = self.cb_status.currentText().strip()
        method = self.cb_method.currentText().strip()
        if st not in ("تسویه نشده", "تسویه‌نشده") and method == "ترکیبی" and self._mixed_components:
            from utils.settlement_engine import reconcile_payment_components
            v_choice = self.cb_variance_choice.currentData() if self.cb_variance_choice.isVisible() else ""
            res = reconcile_payment_components(self.total_amount, self._mixed_components, variance_choice=str(v_choice or ""))
            if not res.ok:
                QMessageBox.warning(
                    self,
                    "عدم تطابق اجزای پرداخت",
                    "\n".join(msg for _, msg in res.errors),
                )
                return
        self.accept()

    def _remove_selected_check_row(self):
        row = self.tbl_checks.currentRow()
        if 0 <= row < len(self._checks_data):
            self._checks_data.pop(row)
            self._refresh_checks_table()
            self._update_summary()

    def _recalc_mixed_totals(self):
        c_sum = sum(int(x.get("amount") or 0) for x in self._mixed_components if x.get("method") == "نقدی")
        k_sum = sum(int(x.get("amount") or 0) for x in self._mixed_components if x.get("method") == "چکی")
        i_sum = sum(int(x.get("amount") or 0) for x in self._mixed_components if x.get("method") == "اقساطی")
        paid_sum = sum(
            int(x.get("amount") or 0)
            for x in self._mixed_components
            if bool(x.get("is_paid")) or str(x.get("status") or "").lower() in ("paid", "cleared", "settled")
        )
        for w, v in ((self.pr_split_cash, c_sum), (self.pr_split_check, k_sum), (self.pr_split_inst, i_sum), (self.pr_paid, paid_sum)):
            w.blockSignals(True)
            w.set_value(v)
            w.blockSignals(False)

    def _toggle_selected_mixed_component(self):
        row = self.tbl_mixed.currentRow()
        if 0 <= row < len(self._mixed_components):
            cur = bool(self._mixed_components[row].get("is_paid"))
            self._mixed_components[row]["is_paid"] = not cur
            self._mixed_components[row]["status"] = "paid" if not cur else "pending"
            self._refresh_mixed_table()
            self._recalc_mixed_totals()
            self._update_summary()

    def _move_selected_mixed_component(self, delta: int):
        row = self.tbl_mixed.currentRow()
        new_row = row + delta
        if 0 <= row < len(self._mixed_components) and 0 <= new_row < len(self._mixed_components):
            self._mixed_components[row], self._mixed_components[new_row] = self._mixed_components[new_row], self._mixed_components[row]
            self._refresh_mixed_table()
            self.tbl_mixed.selectRow(new_row)
            self._update_summary()

    def _remove_selected_mixed_component(self):
        row = self.tbl_mixed.currentRow()
        if 0 <= row < len(self._mixed_components):
            self._mixed_components.pop(row)
            self._refresh_mixed_table()
            self._recalc_mixed_totals()
            self._update_summary()

    def _add_check_row(self):
        amt = self.pr_chk_add_amt.get_value()
        if amt <= 0:
            return
        self._checks_data.append({
            "due_date": self.dt_chk_due.get_date(),
            "amount": amt,
            "status": self.cb_chk_status.currentData() or "pending",
            "status_label": self.cb_chk_status.currentText(),
        })
        self._refresh_checks_table()
        self._update_summary()

    def _refresh_checks_table(self):
        self.tbl_checks.setRowCount(len(self._checks_data))
        for r, item in enumerate(self._checks_data):
            self.tbl_checks.setItem(r, 0, QTableWidgetItem(str(item.get("due_date") or "-")))
            self.tbl_checks.setItem(r, 1, QTableWidgetItem(f"{int(item.get('amount') or 0):,}"))
            self.tbl_checks.setItem(r, 2, QTableWidgetItem(str(item.get("status_label") or item.get("status") or "-")))

    def _add_mixed_component(self):
        amt = self.pr_comp_amt.get_value()
        if amt <= 0:
            return
        ctype = self.cb_comp_type.currentText().strip()
        is_paid = self.chk_comp_paid.isChecked()
        due = self.dt_comp_due.get_date()
        self._mixed_components.append({
            "method": ctype,
            "amount": amt,
            "due_date": due,
            "is_paid": is_paid,
            "status": "paid" if is_paid else "pending",
        })
        self._refresh_mixed_table()
        self._recalc_mixed_totals()
        self._update_summary()

    def _refresh_mixed_table(self):
        self.tbl_mixed.setRowCount(len(self._mixed_components))
        for r, comp in enumerate(self._mixed_components):
            self.tbl_mixed.setItem(r, 0, QTableWidgetItem(str(comp.get("method") or "-")))
            self.tbl_mixed.setItem(r, 1, QTableWidgetItem(f"{int(comp.get('amount') or 0):,}"))
            self.tbl_mixed.setItem(r, 2, QTableWidgetItem(str(comp.get("due_date") or "-")))
            self.tbl_mixed.setItem(r, 3, QTableWidgetItem("تسویه‌شده" if comp.get("is_paid") else "در انتظار"))

    def _on_paid_changed(self):
        self._refresh_variance_selector()
        self._update_summary()

    def _refresh_variance_selector(self):
        st = self.cb_status.currentText().strip()
        if st in ("تسویه نشده", "تسویه‌نشده"):
            self.lbl_variance_choice.setVisible(False)
            self.cb_variance_choice.setVisible(False)
            return
        paid = self.pr_paid.get_value()
        diff = paid - self.total_amount
        if diff > 0:
            self.cb_variance_choice.blockSignals(True)
            self.cb_variance_choice.clear()
            self.cb_variance_choice.addItem("تشدید (سود مازاد)", "تشدید")
            self.cb_variance_choice.addItem("تسویه شده (ثبت مازاد به عنوان طلب)", "تسویه شده")
            if self._initial_variance_choice in ("تسویه شده", "تسویه‌شده", "طلب", "credit"):
                self.cb_variance_choice.setCurrentIndex(1)
            self.cb_variance_choice.blockSignals(False)
            self.lbl_variance_choice.setVisible(True)
            self.cb_variance_choice.setVisible(True)
        elif diff < 0:
            self.cb_variance_choice.blockSignals(True)
            self.cb_variance_choice.clear()
            self.cb_variance_choice.addItem("تخفیف", "تخفیف")
            self.cb_variance_choice.addItem("تسویه ناقص (ثبت مانده به عنوان بدهی)", "تسویه ناقص")
            if self._initial_variance_choice in ("تسویه ناقص", "تسویه جزئی", "بدهی", "debt"):
                self.cb_variance_choice.setCurrentIndex(1)
            self.cb_variance_choice.blockSignals(False)
            self.lbl_variance_choice.setVisible(True)
            self.cb_variance_choice.setVisible(True)
        else:
            self.lbl_variance_choice.setVisible(False)
            self.cb_variance_choice.setVisible(False)

    def _on_split_changed(self):
        if self.cb_method.currentText().strip() == "ترکیبی":
            cash_v = self.pr_split_cash.get_value()
            cleared_chk_v = sum(
                int(c.get("amount") or 0)
                for c in self._checks_data
                if str(c.get("status") or "").lower() == "cleared"
            )
            self.pr_paid.blockSignals(True)
            self.pr_paid.set_value(cash_v + cleared_chk_v)
            self.pr_paid.blockSignals(False)
            self._refresh_variance_selector()
            self._update_summary()

    def _sync_ui(self, *_):
        st = self.cb_status.currentText().strip()
        unsettled = st in ("تسویه نشده", "تسویه‌نشده")
        self.cb_method.setVisible(not unsettled)
        self.pr_paid.setEnabled(not unsettled)
        method = self.cb_method.currentText().strip() if not unsettled else ""
        if unsettled:
            self.pr_paid.blockSignals(True)
            self.pr_paid.set_value(0)
            self.pr_paid.blockSignals(False)
        elif st == "تسویه شده" and method == "نقدی" and self.pr_paid.get_value() == 0:
            self.pr_paid.blockSignals(True)
            self.pr_paid.set_value(self.total_amount)
            self.pr_paid.blockSignals(False)
        self.gb_cash.setVisible((not unsettled) and method == "نقدی")
        self.dt_cash_due.setEnabled(self.chk_cash_future.isChecked())
        self.chk_cash_finalized.setEnabled(self.chk_cash_future.isChecked())
        self.gb_check.setVisible((not unsettled) and method in ("چکی", "ترکیبی"))
        self.gb_inst.setVisible((not unsettled) and method in ("اقساطی", "ترکیبی"))
        self.gb_split.setVisible((not unsettled) and method == "ترکیبی")
        self._refresh_variance_selector()
        self._update_summary()

    def _update_summary(self, *_):
        from utils.settlement_engine import (
            evaluate_amount_variance,
            evaluate_settlement_status,
            get_status_color_hex,
        )

        st = self.cb_status.currentText().strip()
        method = self.cb_method.currentText().strip()
        paid = 0 if st in ("تسویه نشده", "تسویه‌نشده") else self.pr_paid.get_value()
        rem = max(0, self.total_amount - paid)
        if self.gb_inst.isVisible():
            cnt = max(1, int(self.sp_inst_count.value()))
            financed = rem if method != "ترکیبی" else self.pr_split_inst.get_value()
            base_a, extra_a = divmod(financed, cnt)
            self.lbl_inst_preview.setText(
                f"مبلغ تقسیط: {financed:,} تومان | {cnt} قسط × {base_a:,} تومان"
                + (f" (قسط آخر: {base_a + extra_a:,} تومان)" if extra_a else "")
            )

        v_choice = self.cb_variance_choice.currentData() if self.cb_variance_choice.isVisible() else ""
        inst_rows = []
        if self.gb_inst.isVisible():
            cnt = max(1, int(self.sp_inst_count.value()))
            ivl = max(1, int(self.sp_inst_interval.value()))
            s_dt = self.dt_inst_start.get_date()
            for i in range(cnt):
                due_i = add_jalali_days(s_dt, i * ivl, cal_type=self.dt_inst_start.get_calendar_format())
                inst_rows.append({
                    "installment_no": i + 1,
                    "due_date": due_i,
                    "status": "paid" if (i == 0 and self.chk_first_paid.isChecked()) else "pending",
                })
        ev = evaluate_settlement_status(
            settlement_choice=st,
            payment_method=method,
            total_amount=self.total_amount,
            paid_amount=paid,
            cash_due_date=self.dt_cash_due.get_date() if (self.gb_cash.isVisible() and self.chk_cash_future.isChecked()) else "",
            cash_finalized=(not self.chk_cash_future.isChecked()) or self.chk_cash_finalized.isChecked(),
            checks=self._checks_data,
            installments=inst_rows,
            components=self._mixed_components,
            is_purchase=self.is_purchase,
            variance_choice=str(v_choice or ""),
        )
        var_info = evaluate_amount_variance(
            paid,
            self.total_amount,
            v_choice or "",
            is_purchase=self.is_purchase,
            is_dark=resolve_active_dark_theme(parent=self),
        )
        parts = [f"وضعیت: {ev['status']}", f"روش: {ev['method']}", f"پرداختی: {paid:,} تومان"]
        if var_info["surcharge"] > 0:
            parts.append(f"تشدید: {var_info['surcharge']:,} تومان")
        if var_info["discount"] > 0:
            parts.append(f"تخفیف: {var_info['discount']:,} تومان")
        if var_info["credit"] > 0:
            parts.append(f"طلب: {var_info['credit']:,} تومان")
        if var_info["debt"] > 0:
            parts.append(f"بدهی: {var_info['debt']:,} تومان")
        color_hex = get_status_color_hex(ev["status"], is_dark=resolve_active_dark_theme(parent=self))
        self.lbl_live_summary.setStyleSheet(f"font-weight: bold; padding: 6px; color: {color_hex};")
        self.lbl_live_summary.setText(" | ".join(parts))

    def get_result(self) -> dict:
        from utils.settlement_engine import evaluate_amount_variance, evaluate_settlement_status

        st = self.cb_status.currentText().strip()
        unsettled = st in ("تسویه نشده", "تسویه‌نشده")
        method = self.cb_method.currentText().strip() if not unsettled else "نقدی"
        paid = 0 if unsettled else self.pr_paid.get_value()
        v_choice = self.cb_variance_choice.currentData() if self.cb_variance_choice.isVisible() else ""
        var_info = evaluate_amount_variance(paid, self.total_amount, v_choice or "", is_purchase=self.is_purchase)

        inst_rows_res = []
        if (not unsettled) and method in ("اقساطی", "ترکیبی"):
            cnt = max(1, int(self.sp_inst_count.value()))
            ivl = max(1, int(self.sp_inst_interval.value()))
            s_dt = self.dt_inst_start.get_date()
            for i in range(cnt):
                due_i = add_jalali_days(s_dt, i * ivl, cal_type=self.dt_inst_start.get_calendar_format())
                inst_rows_res.append({
                    "installment_no": i + 1,
                    "due_date": due_i,
                    "status": "paid" if (i == 0 and self.chk_first_paid.isChecked()) else "pending",
                })
        ev = evaluate_settlement_status(
            settlement_choice=st,
            payment_method=method,
            total_amount=self.total_amount,
            paid_amount=paid,
            cash_due_date=self.dt_cash_due.get_date() if (self.gb_cash.isVisible() and self.chk_cash_future.isChecked()) else "",
            cash_finalized=(not self.chk_cash_future.isChecked()) or self.chk_cash_finalized.isChecked(),
            checks=self._checks_data,
            installments=inst_rows_res,
            components=self._mixed_components,
            is_purchase=self.is_purchase,
            variance_choice=str(v_choice or ""),
        )

        if unsettled:
            ptype = "partial"
            sub = "تسویه نشده"
            final_status = "تسویه نشده"
        elif method == "چکی":
            ptype = "check"
            sub = "چکی"
            final_status = ev["status"]
        elif method == "اقساطی":
            ptype = "installment"
            sub = "اقساطی"
            final_status = ev["status"]
        elif method == "ترکیبی":
            ptype = "installment" if (self.pr_split_inst.get_value() > 0 or any(c.get("method") == "اقساطی" for c in self._mixed_components)) else (
                "check" if (self.pr_split_check.get_value() > 0 or self._checks_data or any(c.get("method") == "چکی" for c in self._mixed_components)) else "partial"
            )
            sub = "ترکیبی"
            final_status = ev["status"]
        else:
            if var_info["mode"] == "debt":
                ptype = "partial"
                final_status = "تسویه ناقص"
            else:
                ptype = "cash"
                final_status = ev["status"]
            sub = "نقدی"

        inst_plan = None
        if (not unsettled) and method in ("اقساطی", "ترکیبی"):
            inst_down = 0 if method == "ترکیبی" else paid
            inst_plan = {
                "down_payment": inst_down,
                "count": int(self.sp_inst_count.value()),
                "interval_days": int(self.sp_inst_interval.value()),
                "start_due_date": self.dt_inst_start.get_date(),
                "first_installment_paid": bool(self.chk_first_paid.isChecked()),
            }
        return {
            "settlement_status": final_status,
            "settlement_subtype": sub,
            "paid_amount": paid,
            "payment_type": ptype,
            "cash_due_date": self.dt_cash_due.get_date() if (self.gb_cash.isVisible() and self.chk_cash_future.isChecked()) else "",
            "cash_finalized": (not self.chk_cash_future.isChecked()) or self.chk_cash_finalized.isChecked(),
            "check_due_date": self.dt_chk_due.get_date() if self.gb_check.isVisible() else "",
            "check_status": (self.cb_chk_status.currentData() or "pending") if self.gb_check.isVisible() else "",
            "checks": list(self._checks_data),
            "installment_plan": inst_plan,
            "split_breakdown": {
                "cash": self.pr_split_cash.get_value(),
                "check": self.pr_split_check.get_value(),
                "installment": self.pr_split_inst.get_value(),
            } if method == "ترکیبی" else {},
            "mixed_components": list(self._mixed_components),
            "variance": var_info,
            "variance_choice": v_choice or "",
            "summary_text": self.lbl_live_summary.text(),
        }
