"""Builders for the settings tabs (figure tab and one tab per item)."""

import base64
import math
import os

from .qt import QtCore, QtWidgets
from .fields import Form, ComboBox
from .. import model as M
from ..units import DISPLAY_UNITS, from_mm, to_mm
from ..presets import apply_preset
from . import media


def _fmt_len(layout, v):
    unit = layout.display_unit
    return f'{from_mm(v, unit):.4g} {unit}'


def _scroll(form):
    form.finish()
    area = QtWidgets.QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QtWidgets.QFrame.NoFrame)
    area.setWidget(form)
    area.form = form
    return area


# ---------------------------------------------------------------------------
# Figure tab
# ---------------------------------------------------------------------------

class PresetBox(QtWidgets.QWidget):
    def __init__(self, doc, presets):
        super().__init__()
        self.doc = doc
        self.presets = presets
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        row = QtWidgets.QHBoxLayout()
        self.journal = ComboBox()
        self.journal.addItems(sorted(presets))
        self.width_choice = ComboBox()
        self.apply = QtWidgets.QPushButton('Apply')
        row.addWidget(self.journal, 2)
        row.addWidget(self.width_choice, 2)
        row.addWidget(self.apply)
        v.addLayout(row)
        self.notes = QtWidgets.QLabel()
        self.notes.setWordWrap(True)
        self.notes.setStyleSheet('color: #555; font-size: 11px;')
        v.addWidget(self.notes)
        self.current = QtWidgets.QLabel()
        self.current.setStyleSheet('font-size: 11px;')
        v.addWidget(self.current)
        self.journal.currentTextChanged.connect(self._journal_changed)
        self.apply.clicked.connect(self._apply)
        self._journal_changed(self.journal.currentText())

    def _journal_changed(self, name):
        p = self.presets.get(name, {})
        self.width_choice.clear()
        for wname, mm in p.get('widths', {}).items():
            self.width_choice.addItem(f'{wname} ({mm:g} mm)', wname)
        d = p.get('default_width')
        i = self.width_choice.findData(d)
        if i >= 0:
            self.width_choice.setCurrentIndex(i)
        self.notes.setText(p.get('notes', ''))

    def _apply(self):
        p = self.presets.get(self.journal.currentText())
        if p is None:
            return
        wname = self.width_choice.currentData()
        self.doc.edit(f"Apply preset {p['name']}", lambda layout: apply_preset(layout, p, wname))

    def refresh(self, layout):
        self.current.setText(f'Current preset: {layout.preset}' if layout.preset else '')
        # Follow the layout's preset when it changes (load, apply, undo).
        if layout.preset != getattr(self, '_shown_preset', None):
            self._shown_preset = layout.preset
            if layout.preset in self.presets:
                # Signals are blocked during Form.refresh, so update the widths by hand.
                self.journal.setCurrentText(layout.preset)
                self._journal_changed(layout.preset)


def figure_tab(doc, presets):
    # The form edits a flat view in which style attributes look like figure attributes.
    f = Form(doc, lambda layout: _FigureView(layout), 'figure')

    def S(method, attr, label, **kw):
        getattr(f, method)(attr, label, **kw)

    f.section('Figure')
    f.add_length('width', 'Width', minimum=1.0)
    f.add_length('height', 'Height', minimum=1.0)
    f.add_choice('display_unit', 'Units', DISPLAY_UNITS,
                 tip='Units used to show and enter lengths (font sizes and line widths are always in points)')

    f.section('Journal preset')
    pbox = PresetBox(doc, presets)
    f.add_custom(None, pbox, refresh=lambda view: pbox.refresh(view.layout))

    f.section('Fonts')
    S('add_choice', 'font_family', 'Family', choices=list(M.GENERIC_FAMILIES))
    S('add_text', 'font_names', 'Preferred fonts',
      tip='Comma-separated font names, tried in order; the first one installed is used')
    f.add_custom('Resolved font', _ResolvedFont(doc), refresh=None)
    S('add_choice', 'mathtext_fontset', 'Math font', choices=list(M.MATHTEXT_FONTSETS),
      tip="Font for $math$ (not used with LaTeX, where math is in the LaTeX math font)")
    def set_usetex(layout, view, value):
        view.usetex = value
        if value:
            from ..mpl import missing_latex_tools
            missing = missing_latex_tools()
            if missing:   # after the edit, so the status bar keeps it
                msg = f"Use LaTeX: {', '.join(missing)} not found on PATH, so rendering will fail"
                QtCore.QTimer.singleShot(0, lambda: doc.message.emit(msg))

    S('add_bool', 'usetex', 'Use LaTeX', setter=set_usetex,
      tip='Typeset all text with LaTeX (matplotlib\'s text.usetex): \\vec, amsmath, '
          'packages, ...  Needs LaTeX installed.  The preview only approximates it; '
          'use the render window to see the real output.')
    S('add_text', 'latex_preamble', 'LaTeX preamble', multiline=True,
      tip='LaTeX preamble used with "Use LaTeX" (text.latex.preamble), e.g. '
          '\\usepackage{amsmath} or \\usepackage[helvet]{sfmath} for sans-serif math')
    S('add_float', 'font_size', 'Text size')
    S('add_float', 'label_size', 'Axis label size')
    S('add_float', 'tick_label_size', 'Tick label size')
    S('add_float', 'title_size', 'Title size')
    S('add_float', 'legend_size', 'Legend size')

    f.section('Lines')
    S('add_float', 'line_width', 'Line width', step=0.25)
    S('add_float', 'marker_size', 'Marker size', step=0.5)
    S('add_float', 'axes_line_width', 'Axes line width', step=0.1)

    f.section('Ticks and padding')
    S('add_choice', 'tick_direction', 'Tick direction', choices=list(M.TICK_DIRECTIONS))
    S('add_float', 'tick_major_size', 'Major tick length')
    S('add_float', 'tick_minor_size', 'Minor tick length')
    S('add_float', 'tick_major_width', 'Major tick width', step=0.1)
    S('add_float', 'tick_minor_width', 'Minor tick width', step=0.1)
    S('add_float', 'tick_pad', 'Tick label pad')
    S('add_float', 'label_pad', 'Axis label pad')
    S('add_float', 'title_pad', 'Title pad')

    f.section('Panel labels')
    S('add_choice', 'panel_label_format', 'Format', choices=list(M.PANEL_LABEL_FORMATS),
      display=lambda v: f'{v}  →  {M.format_panel_label(v, 0)}, {M.format_panel_label(v, 1)}, …')
    S('add_float', 'panel_label_size', 'Size')
    S('add_choice', 'panel_label_weight', 'Weight', choices=list(M.WEIGHTS))
    S('add_choice', 'panel_label_corner', 'Corner', choices=list(M.CORNERS))
    S('add_length', 'panel_label_dx', 'Offset x',
      tip="Offset of the label's top-left corner from the chosen corner of the axes")
    S('add_length', 'panel_label_dy', 'Offset y')

    f.section('Output')
    S('add_float', 'dpi', 'Raster dpi', suffix='', minimum=10, maximum=10000, step=50, decimals=0)
    S('add_bool', 'editable_text', 'Editable text',
      tip='Embed TrueType fonts in PDF/PS (fonttype 42) and keep SVG text as text')
    S('add_json', 'extra_rcparams', 'Extra rcParams',
      tip='A JSON object of additional matplotlib rcParams, applied last')
    return _scroll(f)


class _FigureView:
    """Flat view of a layout so figure and style attributes read alike."""

    _STYLE_FIELDS = set(M.Style.__dataclass_fields__)

    def __init__(self, layout):
        object.__setattr__(self, 'layout', layout)

    def _owner(self, name):
        layout = object.__getattribute__(self, 'layout')
        return layout.style if name in self._STYLE_FIELDS else layout

    def __getattr__(self, name):
        return getattr(self._owner(name), name)

    def __setattr__(self, name, value):
        setattr(self._owner(name), name, value)


class _ResolvedFont(QtWidgets.QLabel):
    """Shows which font file matplotlib will actually use."""

    def __init__(self, doc):
        super().__init__()
        self.doc = doc
        self.setStyleSheet('color: #555; font-size: 11px;')
        self.setWordWrap(True)
        self._key = None
        doc.changed.connect(self.update_font)
        self.update_font()

    def update_font(self):
        s = self.doc.layout.style
        key = (s.font_family, s.font_names, s.usetex)
        if key == self._key:
            return
        self._key = key
        try:
            from matplotlib import font_manager as fm
            from ..mpl import resolve_font_files, tex_font_name
            path, _ = resolve_font_files(s)
            name = fm.FontProperties(fname=path).get_name()
            if s.usetex:
                tex = tex_font_name(s)
                if tex in ('serif', 'sans-serif', 'monospace', 'cursive'):
                    tex = f'Computer Modern ({tex})'
                self.setText(f'LaTeX: {tex}; preview: {name}')
            else:
                self.setText(f'{name} ({os.path.basename(path)})')
            self.setToolTip(path)
        except Exception as e:
            self.setText(f'could not resolve: {e}'.splitlines()[0])


# ---------------------------------------------------------------------------
# Item tabs
# ---------------------------------------------------------------------------

def _rename(layout, obj, value):
    if not layout.rename(obj.id, value):
        raise ValueError(f'the name {value!r} is empty or already used')


def _common(f, with_box=True):
    f.section('Item')
    f.add_text('name', 'Name', setter=_rename,
               tip='Name used to access this item from Python, e.g. fl["ax1"]')
    if with_box:
        f.section('Position (from bottom left)')
        f.add_length('x', 'Left (x)')
        f.add_length('y', 'Bottom (y)')


def _size_fields(f, aspect_lock=False):
    if aspect_lock:
        def set_w(layout, obj, v):
            obj.w = v
            if obj.lock_aspect:
                obj.h = v * obj.aspect

        def set_h(layout, obj, v):
            obj.h = v
            if obj.lock_aspect and obj.aspect > 0:
                obj.w = v / obj.aspect
        f.add_length('w', 'Width', minimum=0.1, setter=set_w)
        f.add_length('h', 'Height', minimum=0.1, setter=set_h)
    else:
        f.add_length('w', 'Width', minimum=0.1)
        f.add_length('h', 'Height', minimum=0.1)
    edges = QtWidgets.QLabel()
    edges.setStyleSheet('color: #555;')
    f.add_custom('Right / top', edges, refresh=lambda obj: edges.setText(
        f'{_fmt_len(f.doc.layout, obj.x + obj.w)} / {_fmt_len(f.doc.layout, obj.y + obj.h)}'))


def _panel_label_fields(f):
    f.section('Panel label')
    f.add_bool('panel_label', 'Show')
    f.add_text('panel_label_text', 'Text',
               placeholder=lambda layout, obj: f'auto: {layout.panel_labels().get(obj.id, "")}',
               tip='Leave empty for automatic lettering (in tab order); *italic* and **bold** work')
    f.add_choice('panel_label_corner', 'Corner', [''] + list(M.CORNERS),
                 display=lambda v: v or 'figure default')
    f.add_optional_length('panel_label_dx', 'Offset x',
                          placeholder=lambda layout, obj: 'default ' + _fmt_len(layout, layout.style.panel_label_dx))
    f.add_optional_length('panel_label_dy', 'Offset y',
                          placeholder=lambda layout, obj: 'default ' + _fmt_len(layout, layout.style.panel_label_dy))


def axes_tab(doc, item_id):
    f = Form(doc, lambda layout: layout.get(item_id), item_id)
    _common(f)
    _size_fields(f)

    f.section('Axes (optional)')
    f.add_text('xlabel', 'x label', tip='Mathtext ($...$) is allowed')
    f.add_text('ylabel', 'y label')
    f.add_text('title', 'Title')
    f.add_range('xlim', 'x limits')
    f.add_range('ylim', 'y limits')
    f.add_choice('xscale', 'x scale', M.SCALES)
    f.add_choice('yscale', 'y scale', M.SCALES)
    f.add_bool('xticklabels', 'x tick labels')
    f.add_bool('yticklabels', 'y tick labels')

    def others(layout, obj):
        return [''] + [n for n in layout.axes_names() if n != obj.name]
    f.add_choice('sharex', 'Share x with', others, display=lambda v: v or '(none)')
    f.add_choice('sharey', 'Share y with', others, display=lambda v: v or '(none)')
    _panel_label_fields(f)
    return _scroll(f)


def colorbar_tab(doc, item_id):
    f = Form(doc, lambda layout: layout.get(item_id), item_id)
    _common(f)
    _size_fields(f)

    def set_orientation(layout, obj, v):
        if v != obj.orientation:
            # Swap the box so a tall bar becomes a wide one and vice versa.
            if (v == 'horizontal') == (obj.h > obj.w):
                obj.w, obj.h = obj.h, obj.w
        obj.orientation = v

    f.section('Colorbar')
    f.add_choice('orientation', 'Orientation', M.ORIENTATIONS, setter=set_orientation)

    def sides(layout, obj):
        return ['auto'] + (['left', 'right'] if obj.orientation == 'vertical' else ['bottom', 'top'])
    f.add_choice('ticks_side', 'Ticks on', sides,
                 display=lambda v: 'default' if v == 'auto' else v)
    f.add_text('label', 'Label')

    def axes_choices(layout, obj):
        return [''] + layout.axes_names()
    f.add_choice('source', 'Colour scale from', axes_choices, display=lambda v: v or '(not linked)',
                 tip='The axes whose image/mesh this colorbar shows. Then fl.colorbar(name) '
                     'finds it by itself.')

    match = QtWidgets.QPushButton()
    match.setObjectName('match_source')
    match.setToolTip('Give the colorbar the same length and position along its long side '
                     'as the linked axes')

    def match_source(layout, obj):
        src = layout.by_name(obj.source)
        if src is None:
            raise ValueError('link the colorbar to an axes first')
        if obj.orientation == 'vertical':
            obj.y, obj.h = src.y, src.h
        else:
            obj.x, obj.w = src.x, src.w

    match.clicked.connect(lambda: _guarded(doc, 'Match linked axes',
                                           lambda layout: match_source(layout, layout.get(item_id))))

    def refresh_match(obj):
        match.setEnabled(bool(obj.source) and doc.layout.by_name(obj.source) is not None)
        what = 'height' if obj.orientation == 'vertical' else 'width'
        match.setText(f'Match {what} of {obj.source}' if obj.source else 'Match linked axes')
    f.add_custom(None, match, refresh=refresh_match)

    note = QtWidgets.QLabel()
    note.setWordWrap(True)
    note.setStyleSheet('color: #555; font-size: 11px;')

    def refresh_note(obj):
        note.setText(f'In Python: fl.colorbar({obj.name!r})' if obj.source
                     else f'In Python: fl.colorbar(im, {obj.name!r}), where im = ax.imshow(...)')
    f.add_custom(None, note, refresh=refresh_note)
    return _scroll(f)


def text_tab(doc, item_id):
    f = Form(doc, lambda layout: layout.get(item_id), item_id)
    _common(f)
    f.section('Text')
    f.add_text('text', 'Text', multiline=True,
               tip='*italic*, **bold**, ***both*** and mathtext ($...$) are allowed '
                   '(\\* for a star); Ctrl+Enter to apply')
    f.add_optional_float('size', 'Size', placeholder=lambda layout, obj: f'default {layout.style.font_size:g}')
    f.add_choice('weight', 'Weight', M.WEIGHTS)
    f.add_color('color', 'Colour')
    f.add_choice('ha', 'Horizontal align', M.H_ALIGNS)
    f.add_choice('va', 'Vertical align', M.V_ALIGNS)
    f.add_float('rotation', 'Rotation', suffix='°', minimum=-360, maximum=360, step=15, decimals=1)
    return _scroll(f)


_POINT_LABELS = {'arrow': ('Start', 'Tip'), 'box': ('Corner', 'Opposite corner'),
                 'circle': ('Diameter from', 'Diameter to'), 'star': ('Diameter from', 'Diameter to')}


def shape_tab(doc, item_id):
    f = Form(doc, lambda layout: layout.get(item_id), item_id)
    _common(f, with_box=False)
    f.add_choice('kind', 'Type', M.SHAPE_KINDS, tip='Keeps the two points; only the shape changes')

    f.section('Points (from bottom left)')

    def keep_second(attr):
        # Moving the first point keeps the second one where it is.
        def setter(layout, obj, v):
            p2 = (obj.x2, obj.y2)
            setattr(obj, attr, v)
            obj.x2, obj.y2 = p2
        return setter
    point_edits = [f.add_length('x', 'x', setter=keep_second('x')),
                   f.add_length('y', 'y', setter=keep_second('y')),
                   f.add_length('x2', 'x'), f.add_length('y2', 'y')]

    def refresh_point_labels(obj):
        first, second = _POINT_LABELS.get(obj.kind, ('Point 1', 'Point 2'))
        for w, text in zip(point_edits, (f'{first} x', f'{first} y', f'{second} x', f'{second} y')):
            lab = w.parentWidget().layout().labelForField(w)
            if lab is not None:
                lab.setText(text)
    f.on_refresh(refresh_point_labels)

    info = QtWidgets.QLabel()
    info.setStyleSheet('color: #555;')

    def refresh_info(obj):
        lay = doc.layout
        if obj.kind == 'box':
            info.setText(f'{_fmt_len(lay, abs(obj.dx))} × {_fmt_len(lay, abs(obj.dy))}')
        elif obj.kind == 'arrow':
            info.setText(f'length {_fmt_len(lay, math.hypot(obj.dx, obj.dy))}, '
                         f'{math.degrees(math.atan2(obj.dy, obj.dx)):.1f}°')
        else:
            info.setText(f'diameter {_fmt_len(lay, math.hypot(obj.dx, obj.dy))}')
    f.add_custom('Size', info, refresh=refresh_info)

    def reverse(layout, obj):
        obj.x, obj.y, obj.dx, obj.dy = obj.x2, obj.y2, -obj.dx, -obj.dy
    rev = QtWidgets.QPushButton('Reverse direction')
    rev.setObjectName('reverse_arrow')
    rev.clicked.connect(lambda: _guarded(doc, 'Reverse arrow',
                                         lambda layout: reverse(layout, layout.get(item_id))))
    f.add_custom(None, rev, refresh=lambda obj: rev.setVisible(obj.kind == 'arrow'))
    hint = QtWidgets.QLabel('In the preview, drag a point to move it (Shift: steps of 45°), '
                            'or the body to move the whole shape.')
    hint.setWordWrap(True)
    hint.setStyleSheet('color: #555; font-size: 11px;')
    f.add_custom(None, hint)

    # Settings of one type only, in sections that are hidden for the others.
    arrow_box = f.section('Arrow')
    f.add_length('width', 'Shaft width', minimum=0.0)
    f.add_length('head_width', 'Head width', minimum=0.0,
                 tip='Total width of the head (never narrower than the shaft)')
    f.add_length('head_length', 'Head length', minimum=0.0)
    f.add_bool('double_headed', 'Head at both ends')
    star_box = f.section('Star')
    f.add_int('star_points', 'Points', minimum=3, maximum=50)

    f.section('Fill and outline')

    def set_fill(layout, obj, v):
        obj.fill = v
        if not v and obj.edge_width <= 0:
            # Outline only: make sure there is an outline, in the shape's colour.
            obj.edge_width, obj.edge_color = 1.0, obj.color
    f.add_bool('fill', 'Fill', setter=set_fill, tip='Untick for an outline only')
    f.add_color('color', 'Fill colour')
    f.add_float('alpha', 'Opacity', suffix='', minimum=0.0, maximum=1.0, step=0.1)
    f.add_color('edge_color', 'Outline colour', allow_none=True)
    f.add_float('edge_width', 'Outline width', step=0.25, tip='0 for no outline')

    def refresh_sections(obj):
        arrow_box.setVisible(obj.kind == 'arrow')
        star_box.setVisible(obj.kind == 'star')
    f.on_refresh(refresh_sections)
    return _scroll(f)


class SegmentTable(QtWidgets.QTableWidget):
    """The segments of a line item, one row each, in the display unit."""

    def __init__(self, doc, item_id):
        super().__init__(0, 4)
        self.doc, self.item_id = doc, item_id
        self.setObjectName('segments')
        self.verticalHeader().setVisible(False)
        self.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.setMinimumHeight(120)
        self.itemChanged.connect(self._changed)
        self._filling = False

    def refresh(self, obj):
        unit = self.doc.layout.display_unit
        self._filling = True
        try:
            self.setHorizontalHeaderLabels([f'x1 ({unit})', f'y1 ({unit})', f'x2 ({unit})', f'y2 ({unit})'])
            self.setRowCount(len(obj.segments))
            for r, seg in enumerate(obj.segments):
                for c, v in enumerate(seg):
                    cell = self.item(r, c)
                    text = f'{from_mm(v, unit):.4g}'
                    if cell is None:
                        self.setItem(r, c, QtWidgets.QTableWidgetItem(text))
                    elif cell.text() != text:
                        cell.setText(text)
        finally:
            self._filling = False

    def _changed(self, cell):
        if self._filling:
            return
        r, c = cell.row(), cell.column()
        unit = self.doc.layout.display_unit
        try:
            v = to_mm(float(cell.text().strip().replace('−', '-')), unit)
        except ValueError:
            self.doc.message.emit(f'Lines: {cell.text()!r} is not a number')
            self.doc.changed.emit()
            return

        def fn(layout):
            layout.get(self.item_id).segments[r][c] = v
        self.doc.edit('Change line', fn)


def lines_tab(doc, item_id):
    f = Form(doc, lambda layout: layout.get(item_id), item_id)
    _common(f, with_box=False)

    f.section('Lines (from bottom left)')
    table = SegmentTable(doc, item_id)
    f.add_custom(None, table, refresh=table.refresh)
    buttons = QtWidgets.QWidget()
    h = QtWidgets.QHBoxLayout(buttons)
    h.setContentsMargins(0, 0, 0, 0)
    add = QtWidgets.QPushButton('Add line')
    add.setObjectName('add_line')
    remove = QtWidgets.QPushButton('Remove line')
    remove.setObjectName('remove_line')
    h.addWidget(add)
    h.addWidget(remove)

    def add_line(layout):
        obj = layout.get(item_id)
        # A copy of the last line, a little lower.
        x1, y1, x2, y2 = obj.segments[-1] if obj.segments else (20.0, 20.0, 40.0, 20.0)
        obj.segments.append([x1, y1 - 3.0, x2, y2 - 3.0])

    def remove_line(layout):
        obj = layout.get(item_id)
        rows = sorted({i.row() for i in table.selectedIndexes()}) or [len(obj.segments) - 1]
        if len(rows) >= len(obj.segments):
            raise ValueError('a lines item needs at least one line (delete the item instead)')
        obj.segments = [s for i, s in enumerate(obj.segments) if i not in rows]

    add.clicked.connect(lambda: _guarded(doc, 'Add line', add_line))
    remove.clicked.connect(lambda: _guarded(doc, 'Remove line', remove_line))
    f.add_custom(None, buttons,
                 refresh=lambda obj: remove.setEnabled(len(obj.segments) > 1))
    hint = QtWidgets.QLabel('In the preview, drag an end to move it (Shift: steps of 45°), '
                            'or a line to move them all. Remove deletes the selected rows '
                            '(or the last line).')
    hint.setWordWrap(True)
    hint.setStyleSheet('color: #555; font-size: 11px;')
    f.add_custom(None, hint)

    f.section('Style (all lines)')
    f.add_color('color', 'Colour')
    f.add_float('width', 'Width', step=0.25)
    f.add_choice('style', 'Style', M.LINE_STYLES)
    f.add_float('alpha', 'Opacity', suffix='', minimum=0.0, maximum=1.0, step=0.1)
    return _scroll(f)


def image_tab(doc, item_id, is_pdf=False):
    f = Form(doc, lambda layout: layout.get(item_id), item_id)
    _common(f)
    _size_fields(f, aspect_lock=True)

    f.section('PDF' if is_pdf else 'Image')
    file_box = QtWidgets.QWidget()
    h = QtWidgets.QHBoxLayout(file_box)
    h.setContentsMargins(0, 0, 0, 0)
    path_label = QtWidgets.QLabel()
    path_label.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
    choose = QtWidgets.QPushButton('Choose…')
    reload_btn = QtWidgets.QPushButton('Reload')
    h.addWidget(path_label, 1)
    h.addWidget(choose)
    h.addWidget(reload_btn)

    def refresh_path(obj):
        if obj.embed and obj.data:
            state = 'embedded'
        elif obj.path and os.path.exists(doc.abs_path(obj.path)):
            state = 'linked'
        else:
            state = 'missing'
        path_label.setText(f'{os.path.basename(obj.path) or "(none)"}  [{state}]')
        path_label.setToolTip(doc.abs_path(obj.path))

    def load_into(layout, obj, path, keep_box=False):
        info = media.read_media_file(path, is_pdf)
        obj.path = path
        obj.data = info['data'] if obj.embed else ''
        obj.data_format = info['data_format']
        aspect, native = info['aspect'], info['native']
        if is_pdf:
            aspect, n, native = media.pdf_page_geometry(base64.b64decode(info['data']), obj.page)
            if obj.page >= n:
                obj.page = n - 1
        obj.aspect = aspect
        obj.native_w, obj.native_h = native or (None, None)
        if obj.lock_aspect and not keep_box:
            obj.h = obj.w * aspect

    def do_choose():
        filt = 'PDF files (*.pdf)' if is_pdf else 'Images (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.gif)'
        path, _ = QtWidgets.QFileDialog.getOpenFileName(file_box, 'Choose file', doc.base_dir, filt)
        if path:
            _guarded(doc, 'Choose file', lambda layout: load_into(layout, layout.get(item_id), path))

    def do_reload():
        obj = doc.layout.get(item_id)
        p = doc.abs_path(obj.path)
        if not obj.path or not os.path.exists(p):
            doc.message.emit(f'Cannot reload: file {obj.path!r} not found')
            return
        _guarded(doc, 'Reload file', lambda layout: load_into(layout, layout.get(item_id), p, True))

    choose.clicked.connect(do_choose)
    reload_btn.clicked.connect(do_reload)
    f.add_custom('File', file_box, refresh=refresh_path)

    def set_embed(layout, obj, v):
        if v and not obj.data:
            p = doc.abs_path(obj.path)
            if not obj.path or not os.path.exists(p):
                raise ValueError('the linked file was not found, so it cannot be embedded')
            with open(p, 'rb') as fh:
                obj.data = base64.b64encode(fh.read()).decode('ascii')
        elif not v:
            p = doc.abs_path(obj.path)
            if not obj.path or not os.path.exists(p):
                raise ValueError('the source file was not found; keeping the embedded copy')
            obj.data = ''
        obj.embed = v
    f.add_bool('embed', 'Embed in layout', setter=set_embed,
               tip='Store the file inside the layout (recommended), or only link to it')

    if is_pdf:
        def set_page(layout, obj, v):
            raw = media.plmpl.item_bytes(obj, doc.base_dir)
            if raw is not None:
                aspect, n, native = media.pdf_page_geometry(raw, v)
                v = min(v, n - 1)
                obj.aspect = aspect
                obj.native_w, obj.native_h = native
                if obj.lock_aspect:
                    obj.h = obj.w * aspect
            obj.page = v
        f.add_int('page', 'Page (0 based)', setter=set_page)

    def set_lock(layout, obj, v):
        obj.lock_aspect = v
        if v:
            obj.h = obj.w * obj.aspect
    f.add_bool('lock_aspect', 'Keep aspect ratio', setter=set_lock)

    # Original (physical) size: the PDF page box, or pixels / DPI for an image.
    orig_label = QtWidgets.QLabel()
    orig_label.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
    orig_btn = QtWidgets.QPushButton('Set to original size')
    orig_btn.setObjectName('set_original_size')
    orig_btn.setToolTip('Resize to the actual size of the source, keeping the top-left corner')

    def refresh_orig(obj):
        if obj.native_w and obj.native_h:
            layout = doc.layout
            unit = layout.display_unit
            scale = obj.w / obj.native_w
            orig_label.setText(f'{from_mm(obj.native_w, unit):.4g} × {from_mm(obj.native_h, unit):.4g} {unit}'
                               f'  ({scale:.0%})')
            orig_label.setToolTip('')
        else:
            orig_label.setText('unknown' if is_pdf else 'unknown (no DPI in file?)')
            orig_label.setToolTip('The size is read from the file when you press the button')

    def set_original(layout, obj):
        if not (obj.native_w and obj.native_h):
            raw = media.plmpl.item_bytes(obj, doc.base_dir)
            if raw is None:
                raise ValueError('the source file was not found')
            native = media.native_size_mm(raw, is_pdf, obj.page if is_pdf else 0)
            if native is None:
                raise ValueError('the image has no DPI information, so its physical size is unknown')
            obj.native_w, obj.native_h = native
        top = obj.y + obj.h
        obj.w, obj.h = obj.native_w, obj.native_h
        obj.y = top - obj.h

    orig_btn.clicked.connect(lambda: _guarded(doc, 'Set to original size',
                                              lambda layout: set_original(layout, layout.get(item_id))))
    f.add_custom('Original size', orig_label, refresh=refresh_orig)
    f.add_custom(None, orig_btn)
    if not is_pdf:
        f.add_choice('interpolation', 'Interpolation', M.INTERPOLATIONS)
    else:
        note = QtWidgets.QLabel('Shown as a raster in matplotlib; fl.savefig("x.pdf") inserts the '
                                'vector page (needs pymupdf).')
        note.setWordWrap(True)
        note.setStyleSheet('color: #555; font-size: 11px;')
        f.add_custom(None, note)
    _panel_label_fields(f)
    return _scroll(f)


def _guarded(doc, text, fn):
    try:
        doc.edit(text, fn)
    except Exception as e:
        doc.message.emit(f'{text} failed: {e}')
        doc.changed.emit()


def item_tab(doc, item):
    if isinstance(item, M.AxesItem):
        return axes_tab(doc, item.id)
    if isinstance(item, M.ColorbarItem):
        return colorbar_tab(doc, item.id)
    if isinstance(item, M.TextItem):
        return text_tab(doc, item.id)
    if isinstance(item, M.ShapeItem):
        return shape_tab(doc, item.id)
    if isinstance(item, M.LineItem):
        return lines_tab(doc, item.id)
    if isinstance(item, M.PdfItem):
        return image_tab(doc, item.id, is_pdf=True)
    if isinstance(item, M.ImageItem):
        return image_tab(doc, item.id)
    raise TypeError(item)
