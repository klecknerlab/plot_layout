"""Fast QPainter preview of layout items.

Scene coordinates are millimetres with the origin at the *top* left of the
figure (Qt convention); model coordinates are converted with ``Y = H - y``.

The goal is a preview that is close to matplotlib in the details that matter
for layout: the actual font (resolved through matplotlib's font manager),
tick placement (matplotlib's own locators), and the rules matplotlib uses to
place tick labels, axis labels, titles and text alignment.  Each item is
turned into a :class:`DisplayList` once per change and replayed on paint.
"""

import math
import re

from .qt import QtCore, QtGui, Qt
from ..units import PT
from ..model import AxesItem, ColorbarItem, TextItem, ImageItem, PdfItem

QPointF, QRectF, QLineF = QtCore.QPointF, QtCore.QRectF, QtCore.QLineF

#: Fonts are laid out at this pixel size and scaled into scene units.
REF_PX = 100


# ---------------------------------------------------------------------------
# Fonts
# ---------------------------------------------------------------------------

_font_files = {}


def _load_font_file(path):
    if path not in _font_files:
        fid = QtGui.QFontDatabase.addApplicationFont(path)
        fams = QtGui.QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
        _font_files[path] = fams[0] if fams else None
    return _font_files[path]


def resolve_font_family(style):
    """Find the font file matplotlib would use for ``style`` and load it into Qt."""
    try:
        from ..mpl import resolve_font_files
        regular, bold = resolve_font_files(style)
    except Exception:
        return None
    family = _load_font_file(regular)
    if bold != regular:
        _load_font_file(bold)
    return family


class Fonts:
    def __init__(self, style):
        self.family = resolve_font_family(style) or QtGui.QFont().defaultFamily()
        self._cache = {}

    def get(self, weight='normal'):
        """Return ``(QFont, QFontMetricsF, ascent_lp, descent_lp)`` at REF_PX."""
        if weight not in self._cache:
            f = QtGui.QFont(self.family)
            f.setPixelSize(REF_PX)
            f.setBold(weight == 'bold')
            f.setHintingPreference(QtGui.QFont.PreferNoHinting)
            fm = QtGui.QFontMetricsF(f)
            lp = fm.tightBoundingRect('lp')
            self._cache[weight] = (f, fm, -lp.top(), lp.bottom())
        return self._cache[weight]


# ---------------------------------------------------------------------------
# Mathtext approximation
# ---------------------------------------------------------------------------

_GREEK = {name: chr(cp) for name, cp in [
    ('alpha', 0x3b1), ('beta', 0x3b2), ('gamma', 0x3b3), ('delta', 0x3b4), ('epsilon', 0x3b5),
    ('varepsilon', 0x3b5), ('zeta', 0x3b6), ('eta', 0x3b7), ('theta', 0x3b8), ('iota', 0x3b9),
    ('kappa', 0x3ba), ('lambda', 0x3bb), ('mu', 0x3bc), ('nu', 0x3bd), ('xi', 0x3be),
    ('pi', 0x3c0), ('rho', 0x3c1), ('sigma', 0x3c3), ('tau', 0x3c4), ('upsilon', 0x3c5),
    ('phi', 0x3c6), ('varphi', 0x3c6), ('chi', 0x3c7), ('psi', 0x3c8), ('omega', 0x3c9),
    ('Gamma', 0x393), ('Delta', 0x394), ('Theta', 0x398), ('Lambda', 0x39b), ('Xi', 0x39e),
    ('Pi', 0x3a0), ('Sigma', 0x3a3), ('Phi', 0x3a6), ('Psi', 0x3a8), ('Omega', 0x3a9)]}
_SYMBOLS = {
    'times': '×', 'pm': '±', 'mp': '∓', 'cdot': '·', 'circ': '°', 'degree': '°', 'infty': '∞',
    'approx': '≈', 'leq': '≤', 'geq': '≥', 'neq': '≠', 'sim': '∼', 'propto': '∝',
    'partial': '∂', 'nabla': '∇', 'AA': 'Å', 'prime': '′', 'langle': '⟨', 'rangle': '⟩',
    'rightarrow': '→', 'leftarrow': '←', 'to': '→', 'ell': 'ℓ', 'hbar': 'ħ', 'perp': '⊥',
    'parallel': '∥', 'sqrt': '√', 'int': '∫', 'sum': '∑', 'prod': '∏', 'langle': '⟨',
}
_SUP = str.maketrans('0123456789+-=()ni−', '⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱ⁻')
_SUB = str.maketrans('0123456789+-=()−', '₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎₋')


def _math(m):
    m = re.sub(r'\\(?:mathrm|mathbf|mathit|mathsf|mathtt|mathcal|text|mathdefault|operatorname)'
               r'\s*\{([^{}]*)\}', r'\1', m)
    for cmd, rep in ((r'\,', ' '), (r'\;', ' '), (r'\:', ' '), (r'\ ', ' '),
                     (r'\!', ''), (r'\quad', '  '), (r'\%', '%'), (r'\$', '$')):
        m = m.replace(cmd, rep)
    m = re.sub(r'\\([A-Za-z]+)', lambda mo: _GREEK.get(mo.group(1), _SYMBOLS.get(mo.group(1), '')), m)
    m = m.replace('-', '−')
    m = re.sub(r'\^\{([^{}]*)\}|\^(.)', lambda mo: (mo.group(1) or mo.group(2) or '').translate(_SUP), m)
    m = re.sub(r'_\{([^{}]*)\}|_(.)', lambda mo: (mo.group(1) or mo.group(2) or '').translate(_SUB), m)
    return m.replace('{', '').replace('}', '')


def simplify_math(s):
    """Approximate mathtext (``$...$``) with plain Unicode for the preview."""
    if '$' not in s:
        return s
    parts = re.split(r'(?<!\\)\$', s)
    if len(parts) % 2 == 0:   # unbalanced: matplotlib would show it literally
        return s
    return ''.join(_math(p) if i % 2 else p.replace(r'\$', '$') for i, p in enumerate(parts))


# ---------------------------------------------------------------------------
# Text placement
# ---------------------------------------------------------------------------

class PlacedText:
    """Text laid out like matplotlib (``rotation_mode='anchor'``).

    ``x, y`` are scene mm; ``size`` in points.  ``bbox`` is the scene
    bounding box.
    """

    def __init__(self, fonts, text, x, y, size, ha='left', va='baseline', rotation=0.0,
                 weight='normal'):
        font, fm, asc_lp, desc_lp = fonts.get(weight)
        self.font = font
        lines = simplify_math(str(text)).split('\n')
        info = []
        for ln in lines:
            r = fm.tightBoundingRect(ln) if ln.strip() else QRectF()
            info.append((ln, fm.horizontalAdvance(ln), max(asc_lp, -r.top()), max(desc_lp, r.bottom())))
        # Baselines (y down, first baseline at 0), following matplotlib's Text._get_layout.
        ys = [0.0]
        for i in range(1, len(info)):
            ys.append(ys[-1] + info[i - 1][3] + 1.2 * max(asc_lp, info[i][2]))
        width = max(w for _, w, _, _ in info)
        top = -info[0][2]
        bottom = ys[-1] + info[-1][3]

        offx = {'left': 0.0, 'center': -width / 2, 'right': -width}.get(ha, 0.0)
        if va == 'top':
            dy = -top
        elif va == 'bottom':
            dy = -bottom
        elif va == 'center':
            dy = -(top + bottom) / 2
        elif va == 'center_baseline':
            dy = info[0][2] / 2
        else:   # baseline: of the last line
            dy = -ys[-1]
        frac = {'left': 0.0, 'center': 0.5, 'right': 1.0}.get(ha, 0.0)
        self.lines = [(offx + (width - w) * frac, y0 + dy, ln)
                      for (ln, w, _, _), y0 in zip(info, ys)]
        s = size * PT / REF_PX
        t = QtGui.QTransform()
        t.translate(x, y)
        if rotation:
            t.rotate(-rotation)
        t.scale(s, s)
        self.transform = t
        self.bbox = t.mapRect(QRectF(offx, top + dy, width, bottom - top))

    def paint(self, painter, color):
        painter.save()
        painter.setTransform(self.transform, True)
        painter.setFont(self.font)
        painter.setPen(QtGui.QPen(color))
        for lx, ly, ln in self.lines:
            painter.drawText(QPointF(lx, ly), ln)
        painter.restore()


# ---------------------------------------------------------------------------
# Ticks
# ---------------------------------------------------------------------------

def _nbins(length_mm, fontsize, axis):
    """matplotlib's Axis.get_tick_space(), clipped like MaxNLocator('auto')."""
    size = fontsize * (3 if axis == 'x' else 2)
    n = int(math.floor(length_mm / PT / size)) if size > 0 else 9
    return n


def _fmt_linear(vals):
    for d in range(0, 8):
        if all(abs(round(v, d) - v) <= 1e-9 * max(1.0, abs(v)) for v in vals):
            break
    out = []
    for v in vals:
        v = round(v, d)
        if v == 0:
            v = 0.0
        out.append(f'{v:.{d}f}'.replace('-', '−'))
    return out


def compute_ticks(lim, scale, length_mm, fontsize, axis):
    """Major ``[(fraction, label)]`` and minor ``[fraction]`` tick positions."""
    import numpy as np
    from matplotlib import ticker
    n = _nbins(length_mm, fontsize, axis)
    if scale == 'log':
        lo, hi = lim if lim else (1.0, 100.0)
        if lo <= 0 or hi <= 0 or lo == hi:
            lo, hi = 1.0, 100.0
        a, b = sorted((lo, hi))
        la, lb = math.log10(lo), math.log10(hi)
        frac = lambda v: (math.log10(v) - la) / (lb - la)
        major = ticker.LogLocator(base=10, numticks=int(np.clip(n, 2, 9))).tick_values(a, b)
        minor = ticker.LogLocator(base=10, subs=np.arange(2, 10), numticks=100).tick_values(a, b)
        majors = []
        for v in major:
            f = frac(v)
            if -1e-9 <= f <= 1 + 1e-9:
                e = int(round(math.log10(v)))
                majors.append((f, '10' + str(e).replace('-', '−').translate(_SUP)))
        minors = [frac(v) for v in minor if -1e-9 <= frac(v) <= 1 + 1e-9]
        return majors, minors

    lo, hi = lim if lim else (0.0, 1.0)
    if lo == hi:
        lo, hi = lo - 1, hi + 1
    a, b = sorted((lo, hi))
    locator = ticker.MaxNLocator(nbins=max(min(n, 9), 1), steps=[1, 2, 2.5, 5, 10])
    vals = [v for v in locator.tick_values(a, b) if a - 1e-9 * (b - a) <= v <= b + 1e-9 * (b - a)]
    labels = _fmt_linear(vals)
    return [((v - lo) / (hi - lo), lab) for v, lab in zip(vals, labels)], []


# ---------------------------------------------------------------------------
# Display lists
# ---------------------------------------------------------------------------

BLACK = QtGui.QColor('black')
VIRIDIS = ['#440154', '#482878', '#3e4a89', '#31688e', '#26828e', '#1f9e89',
           '#35b779', '#6ece58', '#b5de2b', '#fde725']


class DisplayList:
    def __init__(self):
        self.ops = []
        self.bounds = QRectF()
        #: Union of everything drawn by matplotlib for this item (for the extent outline).
        self.extent = QRectF()

    def _grow(self, r):
        self.bounds = r if self.bounds.isNull() else self.bounds.united(r)

    def line(self, x1, y1, x2, y2, width, color=BLACK):
        self.ops.append(('line', QLineF(x1, y1, x2, y2), width, color))
        self._grow(QRectF(QPointF(x1, y1), QPointF(x2, y2)).normalized()
                   .adjusted(-width, -width, width, width))

    def rect(self, r, width=0.0, color=BLACK, fill=None):
        self.ops.append(('rect', QRectF(r), width, color, fill))
        self._grow(QRectF(r).adjusted(-width, -width, width, width))

    def text(self, placed, color=BLACK):
        self.ops.append(('text', placed, color))
        self._grow(placed.bbox)

    def image(self, r, qimage):
        self.ops.append(('image', QRectF(r), qimage))
        self._grow(r)

    def gradient(self, r, vertical):
        g = QtGui.QLinearGradient(r.bottomLeft(), r.topLeft() if vertical else r.bottomRight())
        for i, c in enumerate(VIRIDIS):
            g.setColorAt(i / (len(VIRIDIS) - 1), QtGui.QColor(c))
        self.ops.append(('rect', QRectF(r), 0.0, BLACK, QtGui.QBrush(g)))
        self._grow(r)

    def placeholder(self, r, label, fonts):
        self.ops.append(('placeholder', QRectF(r), label))
        self._grow(r)

    def finish(self):
        self.extent = QRectF(self.bounds)

    def paint(self, painter):
        for op in self.ops:
            kind = op[0]
            if kind == 'line':
                _, ln, w, color = op
                pen = QtGui.QPen(color, w)
                pen.setCapStyle(Qt.FlatCap)
                painter.setPen(pen)
                painter.drawLine(ln)
            elif kind == 'rect':
                _, r, w, color, fill = op
                if w > 0:
                    pen = QtGui.QPen(color, w)
                    pen.setJoinStyle(Qt.MiterJoin)
                    painter.setPen(pen)
                else:
                    painter.setPen(Qt.NoPen)
                painter.setBrush(fill if fill is not None else Qt.NoBrush)
                painter.drawRect(r)
            elif kind == 'text':
                op[1].paint(painter, op[2])
            elif kind == 'image':
                _, r, img = op
                painter.drawImage(r, img)
            elif kind == 'placeholder':
                _, r, label = op
                painter.setPen(Qt.NoPen)
                painter.setBrush(QtGui.QColor(225, 225, 225))
                painter.drawRect(r)
                pen = QtGui.QPen(QtGui.QColor(150, 150, 150), 0)
                painter.setPen(pen)
                painter.drawLine(r.topLeft(), r.bottomRight())
                painter.drawLine(r.topRight(), r.bottomLeft())
                painter.save()
                f = painter.font()
                f.setPixelSize(12)
                painter.setFont(f)
                # Text in device pixels, so it stays readable at any zoom.
                center = painter.worldTransform().map(r.center())
                painter.resetTransform()
                painter.setPen(QtGui.QColor(90, 90, 90))
                fmt = QtGui.QFontMetricsF(f)
                w = fmt.horizontalAdvance(label)
                painter.drawText(QPointF(center.x() - w / 2, center.y() + 4), label)
                painter.restore()


# ---------------------------------------------------------------------------
# Item builders
# ---------------------------------------------------------------------------

class Context:
    """Everything an item builder needs besides the item itself."""

    def __init__(self, layout, fonts, media, base_dir):
        self.layout = layout
        self.style = layout.style
        self.fonts = fonts
        self.media = media
        self.base_dir = base_dir
        self.H = layout.height
        self.labels = layout.panel_labels()


def _tick_extent(direction, length):
    """(start, end) of a tick measured outward from the spine."""
    if direction == 'in':
        return -length, 0.0
    if direction == 'inout':
        return -length / 2, length / 2
    return 0.0, length


def build_axis(dl, ctx, rect, side, majors, minors, show_labels, label):
    """Ticks, tick labels and axis label of one side of a rectangle.

    Returns the outward extent (mm) from the spine.
    """
    s = ctx.style
    fonts = ctx.fonts
    L, T, R, B = rect.left(), rect.top(), rect.right(), rect.bottom()
    horiz = side in ('bottom', 'top')
    spine = {'bottom': B, 'top': T, 'left': L, 'right': R}[side]
    sign = 1.0 if side in ('bottom', 'right') else -1.0

    def pos(f, off):
        o = spine + sign * off
        if horiz:
            return L + f * (R - L), o
        return o, B - f * (B - T)

    def outward(r):
        return {'bottom': r.bottom() - B, 'top': T - r.top(),
                'left': L - r.left(), 'right': r.right() - R}[side]

    maj0, maj1 = _tick_extent(s.tick_direction, s.tick_major_size * PT)
    min0, min1 = _tick_extent(s.tick_direction, s.tick_minor_size * PT)
    ext = 0.0
    for f, _ in majors:
        dl.line(*pos(f, maj0), *pos(f, maj1), s.tick_major_width * PT)
    for f in minors:
        dl.line(*pos(f, min0), *pos(f, min1), s.tick_minor_width * PT)
    if majors:
        ext = max(ext, maj1)
    if minors:
        ext = max(ext, min1)

    if show_labels and majors:
        off = s.tick_pad * PT + max(0.0, maj1)
        ha, va = {'bottom': ('center', 'top'), 'top': ('center', 'bottom'),
                  'left': ('right', 'center_baseline'), 'right': ('left', 'center_baseline')}[side]
        for f, txt in majors:
            t = PlacedText(fonts, txt, *pos(f, off), s.tick_label_size, ha, va)
            dl.text(t)
            ext = max(ext, outward(t.bbox))

    if label:
        x, y = pos(0.5, ext + s.label_pad * PT)
        if side == 'bottom':
            t = PlacedText(fonts, label, x, y, s.label_size, 'center', 'top')
        elif side == 'top':
            t = PlacedText(fonts, label, x, y, s.label_size, 'center', 'bottom')
        elif side == 'left':
            t = PlacedText(fonts, label, x, y, s.label_size, 'center', 'bottom', 90)
        else:
            t = PlacedText(fonts, label, x, y, s.label_size, 'center', 'top', 90)
        dl.text(t)
        ext = max(ext, outward(t.bbox))
    return ext


def scene_rect(ctx, geom):
    x, y, w, h = geom
    return QRectF(x, ctx.H - y - h, w, h)


def _shared_lim(ctx, item, attr, share_attr):
    lim = getattr(item, attr)
    seen = {item.name}
    while not lim and getattr(item, share_attr):
        other = ctx.layout.by_name(getattr(item, share_attr))
        if other is None or other.name in seen or not isinstance(other, AxesItem):
            break
        seen.add(other.name)
        item = other
        lim = getattr(item, attr)
    return lim, item


def build_axes(ctx, item, geom):
    s = ctx.style
    dl = DisplayList()
    r = scene_rect(ctx, geom)
    dl.rect(r, fill=QtGui.QColor('white'))
    xlim, xsrc = _shared_lim(ctx, item, 'xlim', 'sharex')
    ylim, ysrc = _shared_lim(ctx, item, 'ylim', 'sharey')
    xmaj, xmin = compute_ticks(xlim, xsrc.xscale, r.width(), s.tick_label_size, 'x')
    ymaj, ymin = compute_ticks(ylim, ysrc.yscale, r.height(), s.tick_label_size, 'y')
    build_axis(dl, ctx, r, 'bottom', xmaj, xmin, item.xticklabels, item.xlabel)
    build_axis(dl, ctx, r, 'left', ymaj, ymin, item.yticklabels, item.ylabel)
    dl.rect(r, s.axes_line_width * PT)
    if item.title:
        dl.text(PlacedText(ctx.fonts, item.title, r.center().x(), r.top() - s.title_pad * PT,
                           s.title_size, 'center', 'baseline'))
    return dl


def build_colorbar(ctx, item, geom):
    s = ctx.style
    dl = DisplayList()
    r = scene_rect(ctx, geom)
    vertical = item.orientation == 'vertical'
    dl.gradient(r, vertical)
    length = r.height() if vertical else r.width()
    majors, _ = compute_ticks((0.0, 1.0), 'linear', length, s.tick_label_size,
                              'y' if vertical else 'x')
    build_axis(dl, ctx, r, item.resolved_ticks_side(), majors, [], True, item.label)
    dl.rect(r, s.axes_line_width * PT)
    return dl


def build_image(ctx, item, geom):
    dl = DisplayList()
    r = scene_rect(ctx, geom)
    img = ctx.media.qimage(item, ctx.base_dir)
    if img is not None:
        dl.image(r, img)
    else:
        what = 'PDF' if isinstance(item, PdfItem) else 'image'
        err = ctx.media.errors.get(item.id, '')
        hint = ' (pymupdf missing?)' if isinstance(item, PdfItem) and 'pymupdf' in err else ''
        dl.placeholder(r, f'{item.name}: no {what}{hint}', ctx.fonts)
    return dl


def build_text(ctx, item, geom=None):
    x, y = (item.x, item.y) if geom is None else geom[:2]
    dl = DisplayList()
    t = PlacedText(ctx.fonts, item.text, x, ctx.H - y,
                   item.size if item.size else ctx.style.font_size,
                   item.ha, item.va, item.rotation, item.weight)
    dl.text(t, to_qcolor(item.color))
    return dl


def build_panel_label(dl, ctx, item, geom):
    text = ctx.labels.get(item.id)
    if not text:
        return
    s = ctx.style
    lx, ly = ctx.layout.panel_label_anchor(item, geom)
    dl.text(PlacedText(ctx.fonts, text, lx, ctx.H - ly, s.panel_label_size, 'left', 'top',
                       weight=s.panel_label_weight))


def build_item(ctx, item, geom=None):
    if item.HAS_BOX and geom is None:
        geom = (item.x, item.y, item.w, item.h)
    if isinstance(item, AxesItem):
        dl = build_axes(ctx, item, geom)
    elif isinstance(item, ColorbarItem):
        dl = build_colorbar(ctx, item, geom)
    elif isinstance(item, ImageItem):
        dl = build_image(ctx, item, geom)
    elif isinstance(item, TextItem):
        dl = build_text(ctx, item, geom)
    else:
        dl = DisplayList()
    dl.finish()
    if item.HAS_PANEL_LABEL:
        build_panel_label(dl, ctx, item, geom)
    return dl


_color_cache = {}


def to_qcolor(c):
    """Convert a matplotlib color spec to a QColor."""
    if c not in _color_cache:
        try:
            from matplotlib.colors import to_rgba
            r, g, b, a = to_rgba(c)
            _color_cache[c] = QtGui.QColor.fromRgbF(r, g, b, a)
        except Exception:
            _color_cache[c] = QtGui.QColor('black')
    return _color_cache[c]
