"""Layout data model.

This module is deliberately free of Qt and matplotlib so that it can be used
from scripts, notebooks and clusters without a GUI stack.

Conventions (matching matplotlib):

* All lengths are stored in millimetres.  Font sizes and line widths are in
  points.
* Positions are measured from the *bottom left* corner of the figure.
* The rectangle of an axes item is the data area (the spines), exactly as
  passed to ``fig.add_axes``.  Tick labels and axis labels hang outside it.
"""

import json
import math
import uuid
import string
from dataclasses import dataclass, field, fields
from typing import Optional

from .units import MM_PER_UNIT

FORMAT_NAME = 'plot_layout'
FORMAT_VERSION = 1

GENERIC_FAMILIES = ('sans-serif', 'serif', 'monospace', 'cursive', 'fantasy')
MATHTEXT_FONTSETS = ('dejavusans', 'dejavuserif', 'cm', 'stix', 'stixsans', 'custom')
TICK_DIRECTIONS = ('out', 'in', 'inout')
WEIGHTS = ('normal', 'bold')
CORNERS = ('top left', 'top right', 'bottom left', 'bottom right')
PANEL_LABEL_FORMATS = ('a', 'A', '(a)', '(A)', 'a)', 'A)', 'a.', 'A.')
SCALES = ('linear', 'log')
H_ALIGNS = ('left', 'center', 'right')
V_ALIGNS = ('baseline', 'bottom', 'center', 'top')
ORIENTATIONS = ('vertical', 'horizontal')
TICK_SIDES = ('auto', 'left', 'right', 'top', 'bottom')
INTERPOLATIONS = ('antialiased', 'none', 'nearest', 'bilinear', 'bicubic')


def length(default=None, **kw):
    """A dataclass field that holds a length (stored in mm)."""
    return field(default=default, metadata={'length': True}, **kw)


def new_id():
    return uuid.uuid4().hex[:10]


# ---------------------------------------------------------------------------
# Style
# ---------------------------------------------------------------------------

@dataclass
class Style:
    """Figure-wide style.  Sizes are in points unless noted."""
    font_family: str = 'sans-serif'
    #: Preferred fonts for the generic family, comma separated, most preferred first.
    font_names: str = 'Arial, Helvetica, DejaVu Sans'
    mathtext_fontset: str = 'dejavusans'
    #: Typeset all text with LaTeX (matplotlib's ``text.usetex``).  Needs LaTeX installed.
    usetex: bool = False
    #: LaTeX preamble (``text.latex.preamble``), used only with ``usetex``.
    latex_preamble: str = r'\usepackage{amsmath}'

    font_size: float = 7.0
    label_size: float = 7.0
    tick_label_size: float = 6.0
    title_size: float = 7.0
    legend_size: float = 6.0

    line_width: float = 1.0
    marker_size: float = 3.0
    axes_line_width: float = 0.5

    tick_direction: str = 'out'
    tick_major_size: float = 3.0
    tick_minor_size: float = 1.5
    tick_major_width: float = 0.5
    tick_minor_width: float = 0.4
    tick_pad: float = 2.0
    label_pad: float = 2.0
    title_pad: float = 4.0

    panel_label_size: float = 8.0
    panel_label_weight: str = 'bold'
    panel_label_format: str = 'a'
    panel_label_corner: str = 'top left'
    #: Offset of the label's top-left corner from the chosen axes corner (mm).
    panel_label_dx: float = length(-7.0)
    panel_label_dy: float = length(2.0)

    dpi: float = 300.0
    #: Keep text as text in PDF/PS (TrueType, fonttype 42) and SVG output.
    editable_text: bool = True
    #: Any additional rcParams, applied last.
    extra_rcparams: dict = field(default_factory=dict)

    def font_name_list(self):
        return [n.strip() for n in self.font_names.split(',') if n.strip()]


# ---------------------------------------------------------------------------
# Items
# ---------------------------------------------------------------------------

@dataclass
class Item:
    TYPE = 'item'
    PREFIX = 'item'
    HAS_BOX = False
    HAS_PANEL_LABEL = False

    HAS_POINTS = False
    #: Model attributes that the preview changes when the item is dragged.
    GEOM = ('x', 'y')

    id: str = field(default_factory=new_id)
    name: str = ''

    def translate(self, dx, dy):
        self.x += dx
        self.y += dy


@dataclass
class BoxItem(Item):
    """An item occupying a rectangle; (x, y) is its bottom left corner."""
    HAS_BOX = True
    GEOM = ('x', 'y', 'w', 'h')

    x: float = length(15.0)
    y: float = length(10.0)
    w: float = length(30.0)
    h: float = length(25.0)


@dataclass
class PanelLabelled(BoxItem):
    HAS_PANEL_LABEL = True

    panel_label: bool = True
    #: Explicit label text; empty means automatic lettering.
    panel_label_text: str = ''
    #: Overrides of the figure defaults; ``None``/empty uses the figure value.
    panel_label_corner: str = ''
    panel_label_dx: Optional[float] = length(None)
    panel_label_dy: Optional[float] = length(None)


@dataclass
class AxesItem(PanelLabelled):
    TYPE = 'axes'
    PREFIX = 'ax'

    xlabel: str = ''
    ylabel: str = ''
    title: str = ''
    xlim: Optional[list] = None
    ylim: Optional[list] = None
    xscale: str = 'linear'
    yscale: str = 'linear'
    xticklabels: bool = True
    yticklabels: bool = True
    #: Name of another axes to share the x/y axis with ('' for none).
    sharex: str = ''
    sharey: str = ''


@dataclass
class ColorbarItem(BoxItem):
    TYPE = 'colorbar'
    PREFIX = 'cbar'

    w: float = length(3.0)
    h: float = length(25.0)
    orientation: str = 'vertical'
    ticks_side: str = 'auto'
    label: str = ''
    #: Name of the axes whose colour scale this colorbar shows (optional).  With
    #: it, ``fl.colorbar('cbar')`` finds the image/mesh in that axes by itself.
    source: str = ''

    def resolved_ticks_side(self):
        if self.orientation == 'horizontal':
            return self.ticks_side if self.ticks_side in ('top', 'bottom') else 'bottom'
        return self.ticks_side if self.ticks_side in ('left', 'right') else 'right'


@dataclass
class TextItem(Item):
    TYPE = 'text'
    PREFIX = 'text'

    x: float = length(10.0)
    y: float = length(10.0)
    text: str = 'Text'
    #: Font size in points; ``None`` uses the figure font size.
    size: Optional[float] = None
    ha: str = 'left'
    va: str = 'baseline'
    rotation: float = 0.0
    weight: str = 'normal'
    color: str = 'black'


@dataclass
class ImageItem(PanelLabelled):
    TYPE = 'image'
    PREFIX = 'img'

    #: Source file, relative to the layout file when possible.
    path: str = ''
    #: If true, the image file is stored in the layout as base64 ``data``.
    embed: bool = True
    data: str = ''
    #: File format of the embedded data (e.g. 'png', 'jpeg').
    data_format: str = ''
    lock_aspect: bool = True
    #: Native aspect ratio (height / width) of the image.
    aspect: float = 1.0
    #: Physical size of the source (the PDF page box, or pixels / DPI for an
    #: image); None if unknown (no DPI in the file, or an older layout).
    native_w: Optional[float] = length(None)
    native_h: Optional[float] = length(None)
    interpolation: str = 'antialiased'


@dataclass
class PdfItem(ImageItem):
    """A page of a PDF file, placed as vector graphics on PDF export.

    In matplotlib it is shown as a raster image (so it appears on screen and
    in raster output); :meth:`plot_layout.mpl.FigureLayout.savefig` replaces
    it with the vector page when saving to PDF.
    """
    TYPE = 'pdf'
    PREFIX = 'pdf'

    #: Page number (0 based).
    page: int = 0


SHAPE_KINDS = ('arrow', 'box', 'circle', 'star')
LINE_STYLES = ('solid', 'dashed', 'dotted', 'dashdot')


class PointsItem(Item):
    """Mixin for items defined by points that are dragged in the preview
    (shapes and lines).  They have no box and are drawn above all axes."""
    HAS_POINTS = True

    def get_points(self):
        raise NotImplementedError

    def set_points(self, pts):
        raise NotImplementedError

    def partner(self, i):
        """Index of the point that stays put when point ``i`` is dragged with Shift."""
        return i ^ 1

    def translate(self, dx, dy):
        self.set_points([(x + dx, y + dy) for x, y in self.get_points()])


@dataclass
class ShapeItem(PointsItem):
    """An arrow, box, circle or star, defined by two points.

    * arrow: from its start ``(x, y)`` to its tip ``(x + dx, y + dy)``;
    * box: the two points are opposite corners;
    * circle and star: the two points are the ends of a diameter (a star's
      tip points at the second one).

    Drawn on top of all axes, like other figure-level artists in matplotlib.
    """
    TYPE = 'shape'
    GEOM = ('x', 'y', 'dx', 'dy')

    kind: str = 'arrow'
    x: float = length(20.0)
    y: float = length(30.0)
    dx: float = length(20.0)
    dy: float = length(-10.0)
    #: Arrows: width of the shaft, and width and length of the head (mm).
    width: float = length(2.0)
    head_width: float = length(5.0)
    head_length: float = length(4.0)
    double_headed: bool = False
    #: Stars: number of points.
    star_points: int = 5
    fill: bool = True
    color: str = '#d62728'
    alpha: float = 1.0
    #: Outline colour and width (pt); a width of 0 means no outline.
    edge_color: str = 'black'
    edge_width: float = 0.0

    @property
    def PREFIX(self):           # new shapes are named arrow1, box1, ...
        return self.kind if self.kind in SHAPE_KINDS else 'shape'

    # The second point, as settable properties (not stored: the file has dx, dy).
    @property
    def x2(self):
        return self.x + self.dx

    @x2.setter
    def x2(self, v):
        self.dx = v - self.x

    @property
    def y2(self):
        return self.y + self.dy

    @y2.setter
    def y2(self, v):
        self.dy = v - self.y

    def get_points(self):
        return [(self.x, self.y), (self.x2, self.y2)]

    def set_points(self, pts):
        (self.x, self.y), (x2, y2) = pts
        self.dx, self.dy = x2 - self.x, y2 - self.y

    def outline(self, pts=None):
        """The shape in mm from the bottom left of the figure.

        ``('circle', (cx, cy), r)`` for a circle, else ``('polygon', [(x, y), ...])``
        (empty if the two points coincide).  ``pts`` overrides the two points.
        """
        (x1, y1), (x2, y2) = pts or self.get_points()
        dx, dy = x2 - x1, y2 - y1
        if self.kind == 'circle':
            return 'circle', ((x1 + x2) / 2, (y1 + y2) / 2), math.hypot(dx, dy) / 2
        if self.kind == 'box':
            if dx == 0 or dy == 0:
                return 'polygon', []
            return 'polygon', [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
        if self.kind == 'star':
            return 'polygon', star_polygon(x1, y1, dx, dy, self.star_points)
        return 'polygon', arrow_polygon(x1, y1, dx, dy, self.width, self.head_width,
                                        self.head_length, self.double_headed)


def star_polygon(x, y, dx, dy, n=5):
    """A star with ``n`` points between ``(x, y)`` and ``(x + dx, y + dy)``
    (the ends of a diameter of its outer circle; one point aims at the second)."""
    n = max(3, int(n))
    R = math.hypot(dx, dy) / 2
    if R < 1e-9:
        return []
    cx, cy = x + dx / 2, y + dy / 2
    a0 = math.atan2(dy, dx)
    # Inner radius of a regular star polygon {n/2}; plainer for 3 and 4 points.
    r = R * math.cos(2 * math.pi / n) / math.cos(math.pi / n) if n >= 5 else 0.4 * R
    pts = []
    for k in range(2 * n):
        rad = R if k % 2 == 0 else r
        a = a0 + k * math.pi / n
        pts.append((cx + rad * math.cos(a), cy + rad * math.sin(a)))
    return pts


def _default_segments():
    return [[20.0, 20.0, 40.0, 20.0]]


@dataclass
class LineItem(PointsItem):
    """One or more straight lines with a common colour, width and style.

    ``segments`` is a list of ``[x1, y1, x2, y2]`` in mm from the bottom left.
    """
    TYPE = 'lines'
    PREFIX = 'lines'
    GEOM = ('segments',)

    segments: list = field(default_factory=_default_segments, metadata={'length': True})
    color: str = 'black'
    #: Line width in points.
    width: float = 1.0
    style: str = 'solid'
    alpha: float = 1.0

    def get_points(self):
        """Both ends of every segment: ``[start0, end0, start1, end1, ...]``."""
        return [p for s in self.segments for p in ((s[0], s[1]), (s[2], s[3]))]

    def set_points(self, pts):
        self.segments = [[*pts[i], *pts[i + 1]] for i in range(0, len(pts) - 1, 2)]


def arrow_polygon(x, y, dx, dy, width, head_width, head_length, double_headed=False):
    """Outline of a block arrow from ``(x, y)`` to ``(x + dx, y + dy)``.

    The head never gets longer than the arrow (half of it when double
    headed), nor narrower than the shaft.
    """
    L = math.hypot(dx, dy)
    if L < 1e-9:
        return []
    ux, uy = dx / L, dy / L
    nx, ny = -uy, ux                       # unit normal, to the left
    hl = max(0.0, min(head_length, L / 2 if double_headed else L))
    w = max(0.0, width) / 2
    hw = max(width, head_width) / 2

    # The left half as (distance along, distance to the left), from start to tip.
    if double_headed:
        half = [(hl, hw), (hl, w)]
    else:
        half = [(0.0, w)]
    half += [(L - hl, w), (L - hl, hw)]
    outline = ([(0.0, 0.0)] if double_headed else []) + half + [(L, 0.0)] \
        + [(a, -c) for a, c in reversed(half)]
    return [(x + ux * a + nx * c, y + uy * a + ny * c) for a, c in outline]


ITEM_TYPES = {cls.TYPE: cls for cls in (AxesItem, ColorbarItem, TextItem, ImageItem, PdfItem,
                                        ShapeItem, LineItem)}
ITEM_TYPES['arrow'] = ShapeItem     # files from before shapes had other kinds



# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------

@dataclass
class Layout:
    width: float = length(89.0)
    height: float = length(60.0)
    display_unit: str = 'mm'
    preset: str = ''
    style: Style = field(default_factory=Style)
    items: list = field(default_factory=list)

    # -- lookup -----------------------------------------------------------
    def get(self, item_id):
        for item in self.items:
            if item.id == item_id:
                return item
        return None

    def by_name(self, name):
        for item in self.items:
            if item.name == name:
                return item
        return None

    def index(self, item_id):
        for i, item in enumerate(self.items):
            if item.id == item_id:
                return i
        return -1

    def unique_name(self, prefix):
        names = {item.name for item in self.items}
        n = 1
        while f'{prefix}{n}' in names:
            n += 1
        return f'{prefix}{n}'

    def add(self, item):
        if not item.name or self.by_name(item.name) is not None:
            item.name = self.unique_name(item.PREFIX)
        self.items.append(item)
        return item

    def remove(self, item_id):
        item = self.get(item_id)
        if item is None:
            return
        self.items.remove(item)
        self._replace_refs(item.name, '')

    def _replace_refs(self, old, new):
        """Update every reference to the item named ``old`` (sharex/sharey, colorbar source)."""
        for other in self.items:
            if isinstance(other, AxesItem):
                if other.sharex == old:
                    other.sharex = new
                if other.sharey == old:
                    other.sharey = new
            elif isinstance(other, ColorbarItem) and other.source == old:
                other.source = new

    def rename(self, item_id, new_name):
        """Rename an item, updating references.  Returns False if the name is taken."""
        item = self.get(item_id)
        new_name = new_name.strip()
        if item is None or not new_name:
            return False
        other = self.by_name(new_name)
        if other is not None and other is not item:
            return False
        old = item.name
        item.name = new_name
        self._replace_refs(old, new_name)
        return True

    def axes_names(self):
        return [item.name for item in self.items if isinstance(item, AxesItem)]

    # -- panel labels -----------------------------------------------------
    def panel_labels(self):
        """Return ``{item_id: label_text}`` for all items with a panel label.

        Automatic labels are lettered in item order, skipping items that use
        explicit text.
        """
        labels = {}
        n = 0
        fmt = self.style.panel_label_format
        for item in self.items:
            if not (item.HAS_PANEL_LABEL and item.panel_label):
                continue
            if item.panel_label_text:
                labels[item.id] = item.panel_label_text
            else:
                labels[item.id] = format_panel_label(fmt, n)
                n += 1
        return labels

    def panel_label_anchor(self, item, geom=None):
        """Position (mm, from bottom left) of the panel label's top-left corner.

        ``geom`` optionally overrides the item's ``(x, y, w, h)``.
        """
        s = self.style
        x, y, w, h = geom if geom is not None else (item.x, item.y, item.w, item.h)
        corner = item.panel_label_corner or s.panel_label_corner
        dx = s.panel_label_dx if item.panel_label_dx is None else item.panel_label_dx
        dy = s.panel_label_dy if item.panel_label_dy is None else item.panel_label_dy
        x += w if 'right' in corner else 0.0
        y += h if 'top' in corner else 0.0
        return x + dx, y + dy

    # -- serialization ----------------------------------------------------
    def to_dict(self):
        return {
            'format': FORMAT_NAME,
            'version': FORMAT_VERSION,
            'length_unit': 'mm',
            'figure': {
                'width': self.width,
                'height': self.height,
                'display_unit': self.display_unit,
                'preset': self.preset,
                'style': _dc_to_dict(self.style),
            },
            'items': [dict(type=item.TYPE, **_dc_to_dict(item)) for item in self.items],
        }

    @classmethod
    def from_dict(cls, d):
        if d.get('format', FORMAT_NAME) != FORMAT_NAME:
            raise ValueError(f"not a {FORMAT_NAME} file (format={d.get('format')!r})")
        if d.get('version', FORMAT_VERSION) > FORMAT_VERSION:
            raise ValueError(f"layout file version {d['version']} is newer than "
                             f"this version of plot_layout supports ({FORMAT_VERSION})")
        scale = MM_PER_UNIT[d.get('length_unit', 'mm')]
        fig = d.get('figure', {})
        layout = cls(
            width=fig.get('width', 89.0 / scale) * scale,
            height=fig.get('height', 60.0 / scale) * scale,
            display_unit=fig.get('display_unit', 'mm'),
            preset=fig.get('preset', ''),
            style=_dc_from_dict(Style, fig.get('style', {}), scale),
        )
        for idict in d.get('items', []):
            idict = dict(idict)
            item_cls = ITEM_TYPES.get(idict.pop('type', None))
            if item_cls is None:
                continue
            layout.items.append(_dc_from_dict(item_cls, idict, scale))
        return layout

    def to_json(self, indent=2):
        return json.dumps(self.to_dict(), indent=indent)

    @classmethod
    def from_json(cls, s):
        return cls.from_dict(json.loads(s))

    def save(self, path):
        with open(path, 'w', encoding='utf-8') as f:
            f.write(self.to_json())
            f.write('\n')

    @classmethod
    def load(cls, path):
        with open(path, 'r', encoding='utf-8') as f:
            return cls.from_json(f.read())

    def copy(self):
        return Layout.from_dict(self.to_dict())


def format_panel_label(fmt, n):
    """Format the ``n``-th (0 based) automatic panel label, e.g. ``'(a)'``."""
    letters = ''
    n += 1
    while n > 0:
        n, r = divmod(n - 1, 26)
        letters = string.ascii_lowercase[r] + letters
    if 'A' in fmt:
        return fmt.replace('A', letters.upper(), 1)
    return fmt.replace('a', letters, 1)


def _dc_to_dict(obj):
    out = {}
    for f in fields(obj):
        v = getattr(obj, f.name)
        if isinstance(v, (list, dict)):
            v = json.loads(json.dumps(v))  # cheap deep copy of plain data
        out[f.name] = v
    return out


def _dc_from_dict(cls, d, scale=1.0):
    kw = {}
    for f in fields(cls):
        if f.name not in d:
            continue
        v = d[f.name]
        if f.metadata.get('length') and v is not None:
            v = _scale_lengths(v, scale)
        kw[f.name] = v
    return cls(**kw)


def _scale_lengths(v, scale):
    if isinstance(v, (list, tuple)):
        return [_scale_lengths(e, scale) for e in v]
    return float(v) * scale
