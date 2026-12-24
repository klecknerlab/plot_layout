"""Property forms bound to the document.

A :class:`Form` edits one target object (the figure style, or an item looked
up by id).  Every widget commits through ``Document.edit`` so all changes are
undoable, and :meth:`Form.refresh` updates the widgets from the model.
"""

import json

from .qt import QtCore, QtGui, QtWidgets, Qt, Signal
from ..units import from_mm, to_mm

#: (decimals, single step) for length spin boxes per display unit.
UNIT_SPECS = {'mm': (2, 0.5), 'cm': (3, 0.05), 'in': (3, 0.02), 'pt': (1, 1.0)}


class _NoWheelMixin:
    """Ignore the mouse wheel unless focused, so scrolling the form is safe."""

    def wheelEvent(self, event):
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class SpinBox(_NoWheelMixin, QtWidgets.QDoubleSpinBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setKeyboardTracking(False)
        self.setFocusPolicy(Qt.StrongFocus)


class IntSpinBox(_NoWheelMixin, QtWidgets.QSpinBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setKeyboardTracking(False)
        self.setFocusPolicy(Qt.StrongFocus)


class ComboBox(_NoWheelMixin, QtWidgets.QComboBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.StrongFocus)
        # Do not let long entries widen the settings panel.
        self.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(6)


class LengthEdit(SpinBox):
    """Spin box editing a length stored in mm, shown in the display unit."""

    def __init__(self, minimum_mm=-5000.0, maximum_mm=5000.0, parent=None):
        super().__init__(parent)
        self._min_mm, self._max_mm = minimum_mm, maximum_mm
        self.unit = None
        self.set_unit('mm')

    def set_unit(self, unit):
        if unit == self.unit:
            return
        self.unit = unit
        decimals, step = UNIT_SPECS.get(unit, (3, 0.1))
        blocked = self.blockSignals(True)
        self.setDecimals(decimals)
        self.setSingleStep(step)
        self.setRange(from_mm(self._min_mm, unit), from_mm(self._max_mm, unit))
        self.setSuffix(' ' + unit)
        self.blockSignals(blocked)

    def set_mm(self, v):
        self.setValue(from_mm(v, self.unit))

    def mm(self):
        return to_mm(self.value(), self.unit)


class CommitLineEdit(QtWidgets.QLineEdit):
    """Line edit that emits ``committed`` on Enter or focus loss, if changed."""
    committed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._last = ''
        self.editingFinished.connect(self._finish)

    def set_text(self, s):
        self._last = s
        if self.text() != s:
            self.setText(s)

    def _finish(self):
        if self.text() != self._last:
            self._last = self.text()
            self.committed.emit(self.text())


class CommitTextEdit(QtWidgets.QPlainTextEdit):
    """Multi-line edit; commits on focus loss or Ctrl+Enter."""
    committed = Signal(str)

    def __init__(self, parent=None, lines=3):
        super().__init__(parent)
        self._last = ''
        h = QtGui.QFontMetrics(self.font()).lineSpacing()
        self.setFixedHeight(int(h * lines + 12))
        self.setTabChangesFocus(True)

    def set_text(self, s):
        self._last = s
        if self.toPlainText() != s:
            self.setPlainText(s)

    def _finish(self):
        if self.toPlainText() != self._last:
            self._last = self.toPlainText()
            self.committed.emit(self._last)

    def focusOutEvent(self, event):
        self._finish()
        super().focusOutEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and event.modifiers() & Qt.ControlModifier:
            self._finish()
            return
        super().keyPressEvent(event)


def _parse_float(s):
    s = s.strip().replace('−', '-')
    if not s:
        return None
    return float(s)


class Form(QtWidgets.QWidget):
    """A scrollable property form for one target object."""

    def __init__(self, doc, target, key_prefix, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.target = target            # callable(layout) -> object or None
        self.key_prefix = key_prefix
        self._refreshers = []
        self._length_edits = []
        self._layout = QtWidgets.QVBoxLayout(self)
        self._layout.setContentsMargins(6, 6, 6, 6)
        self._form = None

    # -- structure ------------------------------------------------------------
    def section(self, title):
        box = QtWidgets.QGroupBox(title)
        self._form = QtWidgets.QFormLayout(box)
        self._form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        self._form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._layout.addWidget(box)
        return box

    def finish(self):
        self._layout.addStretch(1)

    def add_row(self, label, widget, tip=None):
        if tip:
            widget.setToolTip(tip)
        if label is None:
            self._form.addRow(widget)
        else:
            self._form.addRow(label, widget)
        return widget

    def obj(self):
        return self.target(self.doc.layout)

    # -- committing -----------------------------------------------------------
    def commit(self, attr, value, label, setter=None):
        def fn(layout):
            obj = self.target(layout)
            if obj is None:
                return
            if setter is not None:
                setter(layout, obj, value)
            else:
                setattr(obj, attr, value)
        try:
            self.doc.edit(f'Change {label.lower()}', fn, merge_key=f'{self.key_prefix}.{attr}')
        except (ValueError, TypeError, OSError) as e:
            self.doc.message.emit(f'{label}: {e}')
            self.doc.changed.emit()

    # -- field types ----------------------------------------------------------
    def add_length(self, attr, label, setter=None, tip=None, minimum=-5000.0, maximum=5000.0):
        w = LengthEdit(minimum, maximum)
        w.valueChanged.connect(lambda _v: self.commit(attr, w.mm(), label, setter))
        self._length_edits.append(w)

        def refresh(obj):
            w.set_unit(self.doc.layout.display_unit)
            w.set_mm(getattr(obj, attr))
        self._refreshers.append(refresh)
        return self.add_row(label, w, tip)

    def add_float(self, attr, label, suffix=' pt', minimum=0.0, maximum=1000.0, step=0.5,
                  decimals=2, setter=None, tip=None):
        w = SpinBox()
        w.setRange(minimum, maximum)
        w.setSingleStep(step)
        w.setDecimals(decimals)
        w.setSuffix(suffix)
        w.valueChanged.connect(lambda v: self.commit(attr, float(v), label, setter))
        self._refreshers.append(lambda obj: w.setValue(getattr(obj, attr)))
        return self.add_row(label, w, tip)

    def add_int(self, attr, label, minimum=0, maximum=100000, setter=None, tip=None):
        w = IntSpinBox()
        w.setRange(minimum, maximum)
        w.valueChanged.connect(lambda v: self.commit(attr, int(v), label, setter))
        self._refreshers.append(lambda obj: w.setValue(int(getattr(obj, attr))))
        return self.add_row(label, w, tip)

    def add_text(self, attr, label, setter=None, tip=None, placeholder=None, multiline=False):
        w = CommitTextEdit() if multiline else CommitLineEdit()
        w.committed.connect(lambda s: self.commit(attr, s, label, setter))

        def refresh(obj):
            w.set_text(str(getattr(obj, attr)))
            if placeholder is not None:
                w.setPlaceholderText(placeholder(self.doc.layout, obj))
        self._refreshers.append(refresh)
        return self.add_row(label, w, tip)

    def add_bool(self, attr, label, setter=None, tip=None):
        w = QtWidgets.QCheckBox()
        w.toggled.connect(lambda v: self.commit(attr, bool(v), label, setter))
        self._refreshers.append(lambda obj: w.setChecked(bool(getattr(obj, attr))))
        return self.add_row(label, w, tip)

    def add_choice(self, attr, label, choices, setter=None, tip=None, display=None, editable=False):
        """``choices``: list of values, or callable(layout, obj) returning one."""
        w = ComboBox()
        w.setEditable(editable)
        display = display or (lambda v: str(v))

        def on_change(_i):
            v = w.currentData()
            if editable and (v is None or w.currentText() != display(v)):
                v = w.currentText()
            self.commit(attr, v, label, setter)
        w.currentIndexChanged.connect(on_change)

        def refresh(obj):
            values = choices(self.doc.layout, obj) if callable(choices) else list(choices)
            current = getattr(obj, attr)
            if current not in values:
                values = values + [current]
            if [w.itemData(i) for i in range(w.count())] != values:
                w.clear()
                for v in values:
                    w.addItem(display(v), v)
            w.setCurrentIndex(values.index(current))
        self._refreshers.append(refresh)
        return self.add_row(label, w, tip)

    def add_optional_float(self, attr, label, suffix='pt', setter=None, tip=None, placeholder=None):
        """Number that may be empty (``None``, meaning "use the default")."""
        w = CommitLineEdit()
        w.setValidator(_OptionalNumberValidator(w))

        def commit(s):
            self.commit(attr, _parse_float(s), label, setter)
        w.committed.connect(commit)

        def refresh(obj):
            v = getattr(obj, attr)
            w.set_text('' if v is None else f'{v:g}')
            if placeholder is not None:
                w.setPlaceholderText(placeholder(self.doc.layout, obj))
        self._refreshers.append(refresh)
        return self.add_row(f'{label} ({suffix})' if suffix else label, w, tip)

    def add_optional_length(self, attr, label, setter=None, tip=None, placeholder=None):
        w = CommitLineEdit()
        w.setValidator(_OptionalNumberValidator(w))
        lab = QtWidgets.QLabel(label)

        def commit(s):
            v = _parse_float(s)
            self.commit(attr, None if v is None else to_mm(v, self.doc.layout.display_unit),
                        label, setter)
        w.committed.connect(commit)

        def refresh(obj):
            unit = self.doc.layout.display_unit
            v = getattr(obj, attr)
            w.set_text('' if v is None else f'{from_mm(v, unit):.4g}')
            lab.setText(f'{label} ({unit})')
            if placeholder is not None:
                w.setPlaceholderText(placeholder(self.doc.layout, obj))
        self._refreshers.append(refresh)
        if tip:
            w.setToolTip(tip)
        self._form.addRow(lab, w)
        return w

    def add_range(self, attr, label, tip=None):
        """A [low, high] pair, or None when either is empty."""
        box = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        lo, hi = CommitLineEdit(), CommitLineEdit()
        for e, ph in ((lo, 'auto'), (hi, 'auto')):
            e.setValidator(_OptionalNumberValidator(e))
            e.setPlaceholderText(ph)
        h.addWidget(lo)
        h.addWidget(QtWidgets.QLabel('to'))
        h.addWidget(hi)

        def commit(_s):
            a, b = _parse_float(lo.text()), _parse_float(hi.text())
            if (a is None) != (b is None):
                return   # wait until both are given (or both cleared)
            self.commit(attr, None if a is None else [a, b], label)
        lo.committed.connect(commit)
        hi.committed.connect(commit)

        def refresh(obj):
            v = getattr(obj, attr)
            if v:
                lo.set_text(f'{v[0]:g}')
                hi.set_text(f'{v[1]:g}')
            elif not (lo.hasFocus() or hi.hasFocus()):
                lo.set_text('')
                hi.set_text('')
        self._refreshers.append(refresh)
        return self.add_row(label, box, tip)

    def add_json(self, attr, label, tip=None):
        w = CommitTextEdit(lines=4)
        w.setPlaceholderText('{"axes.grid": true}')

        def commit(s):
            try:
                v = json.loads(s) if s.strip() else {}
                if not isinstance(v, dict):
                    raise ValueError('must be a JSON object')
            except ValueError as e:
                w.setStyleSheet('QPlainTextEdit { background: #fdd; }')
                self.doc.message.emit(f'{label}: invalid JSON ({e})')
                return
            w.setStyleSheet('')
            self.commit(attr, v, label)
        w.committed.connect(commit)

        def refresh(obj):
            v = getattr(obj, attr)
            if not w.hasFocus():
                w.set_text(json.dumps(v, indent=1) if v else '')
        self._refreshers.append(refresh)
        return self.add_row(label, w, tip)

    def add_custom(self, label, widget, refresh=None, tip=None):
        if refresh is not None:
            self._refreshers.append(refresh)
        return self.add_row(label, widget, tip)

    # -- refresh --------------------------------------------------------------
    def refresh(self):
        obj = self.obj()
        if obj is None:
            return
        for w in self.findChildren(QtWidgets.QWidget):
            w.blockSignals(True)
        try:
            for r in self._refreshers:
                r(obj)
        finally:
            for w in self.findChildren(QtWidgets.QWidget):
                w.blockSignals(False)


class _OptionalNumberValidator(QtGui.QValidator):
    def validate(self, s, pos):
        t = s.strip().replace('−', '-')
        if t in ('', '-', '.', '-.', '+'):
            return (QtGui.QValidator.Intermediate if t else QtGui.QValidator.Acceptable, s, pos)
        try:
            float(t)
            return (QtGui.QValidator.Acceptable, s, pos)
        except ValueError:
            if t.lower().endswith(('e', 'e-', 'e+')):
                return (QtGui.QValidator.Intermediate, s, pos)
            return (QtGui.QValidator.Invalid, s, pos)
