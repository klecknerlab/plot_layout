"""Build matplotlib figures from layout files.

Typical use in a script or notebook::

    import plot_layout as pl

    fl = pl.load_layout('figure1.json')
    fl['ax1'].plot(x, y)
    im = fl['ax2'].imshow(data, aspect='auto')
    fl.colorbar('cbar1')        # if linked to 'ax2' in the layout, or:
    fl.colorbar(im, 'cbar1')
    fl.savefig('figure1.pdf')

``fl.fig`` is the matplotlib Figure and ``fl.axes`` a ``{name: Axes}`` dict.
Always save through ``fl.savefig``: when the layout contains PDF items it
stamps the vector PDF pages into the output (matplotlib can only show them as
raster images).  Never use ``bbox_inches='tight'``, which changes the figure
size.

This module only needs matplotlib (plus numpy/Pillow, which matplotlib
requires).  PDF items additionally need ``pymupdf``.  It never imports Qt.
"""

import base64
import io
import os
import warnings
from contextlib import contextmanager

import matplotlib as mpl

from .model import (Layout, AxesItem, ColorbarItem, TextItem, ImageItem, PdfItem, ShapeItem,
                    LineItem)
from .richtext import RichText, add_rich_text  # noqa: F401  (RichText is public)
from .units import MM_PER_UNIT

MM_PER_IN = MM_PER_UNIT['in']
PT_PER_MM = 72.0 / MM_PER_IN


# ---------------------------------------------------------------------------
# Style
# ---------------------------------------------------------------------------

def style_rcparams(style):
    """Translate a :class:`~plot_layout.model.Style` into a dict of rcParams."""
    s = style
    rc = {}
    family = s.font_family
    rc['font.family'] = family
    if family in ('sans-serif', 'serif', 'monospace', 'cursive', 'fantasy'):
        key = 'font.' + family
        default = list(mpl.rcParamsDefault[key])
        names = s.font_name_list()
        rc[key] = names + [n for n in default if n not in names]
    rc['mathtext.fontset'] = s.mathtext_fontset
    rc['text.usetex'] = bool(s.usetex)
    if s.usetex:
        rc['text.latex.preamble'] = s.latex_preamble or ''

    rc['font.size'] = s.font_size
    rc['axes.labelsize'] = s.label_size
    rc['axes.titlesize'] = s.title_size
    rc['xtick.labelsize'] = s.tick_label_size
    rc['ytick.labelsize'] = s.tick_label_size
    rc['legend.fontsize'] = s.legend_size
    rc['legend.title_fontsize'] = s.legend_size

    rc['lines.linewidth'] = s.line_width
    rc['lines.markersize'] = s.marker_size
    rc['axes.linewidth'] = s.axes_line_width
    rc['patch.linewidth'] = s.axes_line_width

    for ax in ('xtick', 'ytick'):
        rc[f'{ax}.direction'] = s.tick_direction
        rc[f'{ax}.major.size'] = s.tick_major_size
        rc[f'{ax}.minor.size'] = s.tick_minor_size
        rc[f'{ax}.major.width'] = s.tick_major_width
        rc[f'{ax}.minor.width'] = s.tick_minor_width
        rc[f'{ax}.major.pad'] = s.tick_pad
        rc[f'{ax}.minor.pad'] = s.tick_pad
    rc['axes.labelpad'] = s.label_pad
    rc['axes.titlepad'] = s.title_pad

    rc['savefig.dpi'] = s.dpi
    rc['savefig.bbox'] = 'standard'   # never crop: the layout defines the size
    if s.editable_text:
        rc['pdf.fonttype'] = 42
        rc['ps.fonttype'] = 42
        rc['svg.fonttype'] = 'none'

    rc.update(s.extra_rcparams or {})
    return rc


def resolve_font_files(style, italic=False):
    """Font files matplotlib will use for ``style``: ``(regular_path, bold_path)``.

    With ``italic=True``, the italic and bold italic files instead (which may
    be the upright ones, if the font has no italic).  With ``style.usetex``,
    LaTeX draws the text: these are then the closest installed fonts to the
    one it uses (see :func:`tex_font_name`), for the preview.
    """
    from matplotlib import font_manager as fm
    rc = {k: v for k, v in style_rcparams(style).items() if k.startswith('font.')}
    with mpl.rc_context(rc):
        if style.usetex:
            family = _TEX_PREVIEW_FONTS.get(tex_font_name(style), ['cmr10'])
        else:
            family = rc['font.family']
        # A list, not a bare string: a lone string is parsed as a fontconfig pattern.
        prop = fm.FontProperties(family=[family] if isinstance(family, str) else list(family),
                                 style='italic' if italic else 'normal')
        regular = fm.findfont(prop)
        prop.set_weight('bold')
        bold = fm.findfont(prop)
    return regular, bold


#: Installed fonts that look like the LaTeX fonts matplotlib's usetex can use.
_TEX_PREVIEW_FONTS = {
    'times': ['Times New Roman', 'Times', 'Nimbus Roman', 'TeX Gyre Termes', 'STIXGeneral'],
    'palatino': ['Palatino', 'Palatino Linotype', 'TeX Gyre Pagella', 'URW Palladio L'],
    'new century schoolbook': ['New Century Schoolbook', 'Century Schoolbook', 'TeX Gyre Schola'],
    'bookman': ['Bookman', 'Bookman Old Style', 'TeX Gyre Bonum', 'URW Bookman'],
    'charter': ['Charter', 'Bitstream Charter', 'XCharter'],
    'zapf chancery': ['Zapf Chancery', 'Apple Chancery', 'TeX Gyre Chorus'],
    'cursive': ['Zapf Chancery', 'Apple Chancery', 'TeX Gyre Chorus'],
    'helvetica': ['Helvetica', 'Arial', 'Nimbus Sans', 'TeX Gyre Heros', 'Liberation Sans'],
    'avant garde': ['Avant Garde', 'TeX Gyre Adventor', 'URW Gothic'],
    'courier': ['Courier', 'Courier New', 'Nimbus Mono PS', 'TeX Gyre Cursor'],
    # Computer Modern: matplotlib ships these.
    'serif': ['cmr10'], 'computer modern roman': ['cmr10'],
    'sans-serif': ['cmss10'], 'computer modern sans serif': ['cmss10'],
    'monospace': ['cmtt10'], 'computer modern typewriter': ['cmtt10'],
}


def tex_font_name(style):
    """The font LaTeX will typeset text in with ``usetex``, as matplotlib picks it.

    A key of ``matplotlib.texmanager.TexManager._font_preambles``, such as
    ``'helvetica'`` or ``'times'``: the first font named in the family's
    rcParams list that LaTeX knows, else the generic family itself, which
    means Computer Modern.
    """
    from matplotlib.texmanager import TexManager
    known = TexManager._font_preambles
    family = style.font_family.lower()
    if family not in ('serif', 'sans-serif', 'monospace', 'cursive'):
        family = 'serif'      # what TexManager falls back to
    key = 'font.' + family
    for name in style_rcparams(style).get(key, mpl.rcParamsDefault[key]):
        if name.lower() in known:
            return name.lower()
    return family


def missing_latex_tools(raster=True):
    """Programs that matplotlib's usetex needs but that are not on PATH.

    ``latex`` always; ``dvipng`` for raster output (PNG, the render dialog).
    """
    import shutil
    need = ['latex'] + (['dvipng'] if raster else [])
    return [p for p in need if shutil.which(p) is None]


def apply_style(layout):
    """Set the global matplotlib rcParams from a layout (or layout file)."""
    layout, _ = _as_layout(layout)
    mpl.rcParams.update(style_rcparams(layout.style))


@contextmanager
def style_context(layout):
    """Context manager applying the layout's style only temporarily."""
    layout, _ = _as_layout(layout)
    with mpl.rc_context(style_rcparams(layout.style)):
        yield


# ---------------------------------------------------------------------------
# FigureLayout
# ---------------------------------------------------------------------------

class FigureLayout:
    """A matplotlib figure built from a layout.

    Attributes
    ----------
    fig : matplotlib.figure.Figure
    axes : dict
        ``{name: Axes}`` for every axes, colorbar, image and PDF item, in
        layout order.
    texts : dict
        ``{name: Text}`` for the text items.
    shapes : dict
        ``{name: Patch}`` for the shape items (arrows, boxes, circles, stars).
    lines : dict
        ``{name: LineCollection}`` for the line items.
    layout : plot_layout.model.Layout
    """

    def __init__(self, layout, fig, axes, base_dir=None, texts=None, shapes=None, lines=None):
        self.layout = layout
        self.fig = fig
        self.axes = axes
        self.texts = texts or {}
        self.shapes = shapes or {}
        self.lines = lines or {}
        self.base_dir = base_dir

    # -- access -------------------------------------------------------------
    def __getitem__(self, name):
        return self.axes[name]

    def __contains__(self, name):
        return name in self.axes

    def __iter__(self):
        return iter(self.axes)

    def __len__(self):
        return len(self.axes)

    def keys(self):
        return self.axes.keys()

    def values(self):
        return self.axes.values()

    def items(self):
        return self.axes.items()

    def __repr__(self):
        return f'<FigureLayout {self.layout.width:g}x{self.layout.height:g} mm: {list(self.axes)}>'

    # -- helpers -----------------------------------------------------------
    def colorbar(self, *args, **kwargs):
        """Draw a colorbar into a colorbar item.

        ``fl.colorbar('cbar')``
            Uses the colour-mapped artist (``imshow``, ``pcolormesh``,
            ``contourf``, ``scatter(c=...)``, ...) drawn last in the axes the
            colorbar is linked to in the layout ("Colour scale from").
        ``fl.colorbar(mappable, 'cbar')``
            Uses ``mappable``; it may also be an axes (or axes name) to search.

        Other keyword arguments go to ``Figure.colorbar`` (``ticks``,
        ``extend``, ``format``, ``label``, ...).  Returns the ``Colorbar``.
        """
        if len(args) == 1:
            mappable, cax = None, args[0]
        elif len(args) == 2:
            mappable, cax = args
        else:
            raise TypeError('use fl.colorbar("cbar") or fl.colorbar(mappable, "cbar")')
        name = cax if isinstance(cax, str) else getattr(cax, '_plot_layout', {}).get('name')
        if isinstance(cax, str):
            cax = self.axes[cax]
        if mappable is None:
            item = self.layout.by_name(name) if name else None
            source = getattr(item, 'source', '')
            if not source:
                raise ValueError(f'colorbar {name!r} is not linked to an axes in the layout; '
                                 f'pass the mappable: fl.colorbar(im, {name!r})')
            if source not in self.axes:
                raise ValueError(f'colorbar {name!r} is linked to {source!r}, which is not in the layout')
            mappable = source
        if isinstance(mappable, str):
            mappable = self.axes[mappable]
        if hasattr(mappable, 'get_children') and not hasattr(mappable, 'get_cmap'):
            mappable = find_mappable(mappable)
        return colorbar(mappable, cax, **kwargs)

    def text(self, x, y, s, **kwargs):
        """Add text at ``(x, y)`` mm from the bottom left of the figure.

        ``*italic*`` and ``**bold**`` work as in the layout's text items.
        Keyword arguments go to matplotlib's Text (``ha``, ``va``,
        ``fontsize``, ``color``, ...).  Returns the Text.
        """
        return add_rich_text(self.fig, x / self.layout.width, y / self.layout.height, s, **kwargs)

    def panel_label(self, name):
        """The panel label Text artist of an item, or None."""
        return panel_label(self.axes[name])

    def pdf_items(self):
        return [item for item in self.layout.items if isinstance(item, PdfItem)]

    # -- output --------------------------------------------------------------
    def savefig(self, fname, **kwargs):
        """Save the figure; PDF items are inserted as vector graphics in PDF output.

        Accepts the same arguments as ``Figure.savefig``, except
        ``bbox_inches`` (the layout defines the figure size).

        In PDF output the pages are stacked like on screen: the other axes
        below, then the PDF pages, then what is drawn in the PDF items' own
        axes and the figure-level artists (text, shapes, lines, panel labels,
        ``fig.legend``) on top.
        """
        if kwargs.get('bbox_inches') not in (None, 'standard'):
            raise ValueError("plot_layout: bbox_inches would change the figure size "
                             "set by the layout; leave it unset")
        fmt = kwargs.get('format')
        if fmt is None and isinstance(fname, (str, os.PathLike)):
            fmt = os.path.splitext(os.fspath(fname))[1][1:].lower() or None
        if fmt is None:
            fmt = mpl.rcParams['savefig.format']
        pdf_items = self.pdf_items()

        if fmt != 'pdf' or not pdf_items:
            return self.fig.savefig(fname, **kwargs)

        pymupdf = _import_pymupdf()
        fig = self.fig
        kwargs['format'] = 'pdf'
        pdf_axes = [self.axes[i.name] for i in pdf_items if i.name in self.axes]
        rasters = [im for ax in pdf_axes for im in ax.get_images()]
        top = [a for a in (fig.artists + fig.patches + fig.lines + fig.texts + fig.images
                           + fig.legends) if a.get_visible()]
        drawn_on_pdfs = any(a.get_visible() and a not in rasters
                            for ax in pdf_axes for a in _content(ax))

        # Below the PDF pages: everything else (the PDF items' axes are hidden).
        buf = io.BytesIO()
        with _hidden(pdf_axes + top):
            fig.savefig(buf, **kwargs)
        # Above them, on a transparent page: figure-level artists, and whatever
        # was drawn in the PDF items' axes (without the raster stand-ins).
        top_pdf = None
        if top or drawn_on_pdfs:
            buf2 = io.BytesIO()
            others = [ax for ax in fig.axes if not any(ax is a for a in pdf_axes)]
            with _hidden(others + rasters + [fig.patch]):
                fig.savefig(buf2, **dict(kwargs, transparent=True))
            top_pdf = pymupdf.open(stream=buf2.getvalue(), filetype='pdf')

        out = pymupdf.open(stream=buf.getvalue(), filetype='pdf')
        page = out[0]
        H = self.layout.height
        for item in pdf_items:
            raw = item_bytes(item, self.base_dir)
            if raw is None:
                warnings.warn(f"plot_layout: PDF for {item.name!r} not found; skipped")
                continue
            src = pymupdf.open(stream=raw, filetype='pdf')
            rect = pymupdf.Rect(item.x * PT_PER_MM, (H - item.y - item.h) * PT_PER_MM,
                                (item.x + item.w) * PT_PER_MM, (H - item.y) * PT_PER_MM)
            pno = min(max(int(item.page), 0), src.page_count - 1)
            page.show_pdf_page(rect, src, pno, keep_proportion=False)
            src.close()
        if top_pdf is not None:
            page.show_pdf_page(page.rect, top_pdf, 0, keep_proportion=False)
            top_pdf.close()

        data = out.tobytes(garbage=3, deflate=True)
        out.close()
        if hasattr(fname, 'write'):
            fname.write(data)
        else:
            with open(fname, 'wb') as f:
                f.write(data)


# ---------------------------------------------------------------------------
# Figure construction
# ---------------------------------------------------------------------------

def load_layout(path, apply_style=True, fig=None):
    """Create a figure from a layout file.

    Parameters
    ----------
    path : str or path-like
        The layout (.json) file.
    apply_style : bool
        If true (default), the global rcParams are updated from the layout's
        style, so that everything you plot afterwards uses it.
    fig : matplotlib Figure, optional
        Use an existing figure instead of creating one with pyplot.

    Returns
    -------
    FigureLayout
        Index it by item name to get the axes; ``.fig`` is the Figure.
    """
    layout, base_dir = _as_layout(path)
    return build_figure(layout, base_dir=base_dir, apply_style=apply_style, fig=fig)


def build_figure(layout, base_dir=None, apply_style=True, fig=None):
    """Like :func:`load_layout`, but from a :class:`Layout` (or dict/path)."""
    layout, file_dir = _as_layout(layout)
    if base_dir is None:
        base_dir = file_dir or os.getcwd()
    if apply_style:
        mpl.rcParams.update(style_rcparams(layout.style))

    size = (layout.width / MM_PER_IN, layout.height / MM_PER_IN)
    if fig is None:
        import matplotlib.pyplot as plt
        fig = plt.figure(figsize=size)
    else:
        fig.set_size_inches(size)

    W, H = layout.width, layout.height
    style = layout.style
    labels = layout.panel_labels()
    axes = {}
    texts = {}
    shapes = {}
    lines = {}
    mm = None

    def rect(item):
        return [item.x / W, item.y / H, item.w / W, item.h / H]

    for item in layout.items:
        info = {'name': item.name, 'type': item.TYPE}

        if isinstance(item, AxesItem):
            ax = fig.add_axes(rect(item), label=item.name)
            if item.xscale != 'linear':
                ax.set_xscale(item.xscale)
            if item.yscale != 'linear':
                ax.set_yscale(item.yscale)
            if item.xlim:
                ax.set_xlim(*item.xlim)
            if item.ylim:
                ax.set_ylim(*item.ylim)
            if item.xlabel:
                ax.set_xlabel(item.xlabel)
            if item.ylabel:
                ax.set_ylabel(item.ylabel)
            if item.title:
                ax.set_title(item.title)
            if not item.xticklabels:
                ax.tick_params(axis='x', labelbottom=False)
            if not item.yticklabels:
                ax.tick_params(axis='y', labelleft=False)

        elif isinstance(item, ColorbarItem):
            ax = fig.add_axes(rect(item), label=item.name)
            side = item.resolved_ticks_side()
            info.update(orientation=item.orientation, ticks_side=side, label=item.label)
            # Until colorbar() is called, show only the axis on the tick side.
            if item.orientation == 'vertical':
                ax.tick_params(axis='x', bottom=False, labelbottom=False)
                ax.yaxis.set_ticks_position(side)
                ax.yaxis.set_label_position(side)
            else:
                ax.tick_params(axis='y', left=False, labelleft=False)
                ax.xaxis.set_ticks_position(side)
                ax.xaxis.set_label_position(side)

        elif isinstance(item, ImageItem):   # includes PdfItem
            ax = fig.add_axes(rect(item), label=item.name)
            ax.set_axis_off()
            img = _read_pdf(item, base_dir, style.dpi) if isinstance(item, PdfItem) \
                else _read_image(item, base_dir)
            if img is not None:
                arr, kw = img
                info['image'] = ax.imshow(arr, aspect='auto', interpolation=item.interpolation,
                                          extent=(0, 1, 0, 1), **kw)
                ax.set_xlim(0, 1)
                ax.set_ylim(0, 1)

        elif isinstance(item, TextItem):
            texts[item.name] = add_rich_text(
                fig, item.x / W, item.y / H, item.text,
                fontsize=item.size if item.size else style.font_size,
                ha=item.ha, va=item.va, rotation=item.rotation,
                rotation_mode='anchor', fontweight=item.weight, color=item.color)
            continue
        elif isinstance(item, (ShapeItem, LineItem)):
            if mm is None:
                from matplotlib.transforms import Affine2D
                mm = Affine2D().scale(1 / MM_PER_IN) + fig.dpi_scale_trans
            if isinstance(item, ShapeItem):
                shapes[item.name] = fig.add_artist(shape_patch(item, mm))
            else:
                lines[item.name] = fig.add_artist(line_collection(item, mm))
            continue
        else:
            continue

        if item.id in labels:
            lx, ly = layout.panel_label_anchor(item)
            info['panel_label'] = add_rich_text(
                fig, lx / W, ly / H, labels[item.id], ha='left', va='top',
                fontsize=style.panel_label_size, fontweight=style.panel_label_weight)

        ax._plot_layout = info
        axes[item.name] = ax

    # Shared axes (after creation, so order does not matter).
    for item in layout.items:
        if isinstance(item, AxesItem):
            ax = axes[item.name]
            if item.sharex and item.sharex in axes and item.sharex != item.name:
                ax.sharex(axes[item.sharex])
            if item.sharey and item.sharey in axes and item.sharey != item.name:
                ax.sharey(axes[item.sharey])

    return FigureLayout(layout, fig, axes, base_dir, texts, shapes, lines)


#: zorder of shapes and lines: above axes (0), below text (3).  Shapes and
#: lines share it, so among them the layout order is the drawing order.
DRAWING_ZORDER = 1.5


def shape_patch(item, transform):
    """A matplotlib patch for a :class:`ShapeItem`; ``transform`` maps mm."""
    from matplotlib.patches import Polygon, Circle
    kind, *geom = item.outline()
    lw = item.edge_width
    kw = dict(transform=transform, facecolor=item.color if item.fill else 'none',
              edgecolor=item.edge_color if lw > 0 else 'none', linewidth=lw,
              alpha=item.alpha if item.alpha < 1 else None,   # else keep the colour's own
              joinstyle='miter', label=item.name, zorder=DRAWING_ZORDER)
    if kind == 'circle':
        return Circle(geom[0], geom[1], **kw)
    return Polygon(geom[0] or [(item.x, item.y)] * 3, closed=True, **kw)


def line_collection(item, transform):
    """A matplotlib LineCollection for a :class:`LineItem`; ``transform`` maps mm."""
    from matplotlib.collections import LineCollection
    segs = [[(s[0], s[1]), (s[2], s[3])] for s in item.segments]
    return LineCollection(segs, transform=transform, colors=item.color, linewidths=item.width,
                          linestyles=item.style, capstyle='butt',
                          alpha=item.alpha if item.alpha < 1 else None,
                          label=item.name, zorder=DRAWING_ZORDER)


def find_mappable(ax):
    """The colour-mapped artist added last to ``ax`` (image, mesh, contours, ...).

    Line contours (``ax.contour``) are only used if there is nothing else, so
    contour lines drawn over an image do not take over its colorbar.
    """
    from matplotlib.cm import ScalarMappable
    from matplotlib.contour import ContourSet
    found = [a for a in ax.get_children()
             if isinstance(a, ScalarMappable) and a.get_array() is not None]
    if not found:
        name = getattr(ax, '_plot_layout', {}).get('name', ax.get_label())
        raise ValueError(f'axes {name!r} has no colour-mapped artist yet (imshow, pcolormesh, '
                         f'contourf, scatter with c=...); draw it before the colorbar')
    filled = [a for a in found if not (isinstance(a, ContourSet) and not a.filled)]
    return (filled or found)[-1]


def colorbar(mappable, cax, **kwargs):
    """Draw a colorbar for ``mappable`` into a colorbar axes from the layout.

    Orientation, tick side and label come from the layout; any keyword
    argument is passed on to ``Figure.colorbar`` and takes precedence.
    """
    info = getattr(cax, '_plot_layout', {})
    kwargs.setdefault('orientation', info.get('orientation', 'vertical'))
    if 'ticks_side' in info and 'location' not in kwargs:
        kwargs.setdefault('ticklocation', info['ticks_side'])
    cb = cax.figure.colorbar(mappable, cax=cax, **kwargs)
    if info.get('label'):
        cb.set_label(info['label'])
    return cb


def panel_label(ax):
    """Return the panel label Text artist of an axes (or None)."""
    return getattr(ax, '_plot_layout', {}).get('panel_label')


# ---------------------------------------------------------------------------
# Skeleton rendering (used by the GUI and the command line)
# ---------------------------------------------------------------------------

def render_skeleton(layout, fname, base_dir=None, dpi=None, format=None):
    """Render the layout with empty axes and dummy colorbars.

    Uses a bare ``Figure`` (no pyplot) and only applies the style
    temporarily, so it does not touch global matplotlib state.
    """
    from matplotlib.figure import Figure
    from matplotlib.cm import ScalarMappable
    from matplotlib.colors import Normalize

    layout, file_dir = _as_layout(layout)
    if base_dir is None:
        base_dir = file_dir
    with style_context(layout):
        fl = build_figure(layout, base_dir=base_dir, apply_style=False, fig=Figure())
        for ax in fl.values():
            if ax._plot_layout['type'] == 'colorbar':
                colorbar(ScalarMappable(Normalize(0, 1), 'viridis'), ax)
        kw = {}
        if dpi is not None:
            kw['dpi'] = dpi
        if format is not None:
            kw['format'] = format
        fl.savefig(fname, **kw)
    return fl


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _as_layout(obj):
    """Return ``(Layout, directory_or_None)`` from a path, dict or Layout."""
    if isinstance(obj, Layout):
        return obj, None
    if isinstance(obj, dict):
        return Layout.from_dict(obj), None
    path = os.fspath(obj)
    return Layout.load(path), os.path.dirname(os.path.abspath(path))


@contextmanager
def _hidden(artists):
    """Temporarily hide the visible ones of ``artists``."""
    hidden = [a for a in artists if a.get_visible()]
    for a in hidden:
        a.set_visible(False)
    try:
        yield
    finally:
        for a in hidden:
            a.set_visible(True)


def _content(ax):
    """What has been drawn in an axes (not its spines, ticks and patch)."""
    out = list(ax.lines) + list(ax.patches) + list(ax.collections) + list(ax.texts) \
        + list(ax.images) + list(ax.artists) + list(ax.tables)
    if ax.legend_ is not None:
        out.append(ax.legend_)
    return out


def _import_pymupdf():
    try:
        import pymupdf
    except ImportError:
        try:
            import fitz as pymupdf
        except ImportError:
            raise ImportError("PDF items need the 'pymupdf' package "
                              "(pip install pymupdf)") from None
    return pymupdf


def item_bytes(item, base_dir=None):
    """Raw file bytes of an image/PDF item (embedded or from disk), or None."""
    if item.embed and item.data:
        return base64.b64decode(item.data)
    if item.path:
        path = item.path
        if not os.path.isabs(path) and base_dir:
            path = os.path.join(base_dir, path)
        if os.path.exists(path):
            with open(path, 'rb') as f:
                return f.read()
    return None


def _read_image(item, base_dir):
    import numpy as np
    from PIL import Image

    raw = item_bytes(item, base_dir)
    if raw is None:
        warnings.warn(f"plot_layout: image for {item.name!r} not found "
                      f"(path={item.path!r}); leaving it blank")
        return None
    img = Image.open(io.BytesIO(raw))
    if img.mode not in ('L', 'RGB', 'RGBA'):
        img = img.convert('RGBA')
    arr = np.asarray(img)
    kw = {}
    if img.mode == 'L':
        kw = dict(cmap='gray', vmin=0, vmax=255)
    return arr, kw


def render_pdf_page(raw, page=0, dpi=150):
    """Rasterize one page of a PDF (bytes) to an RGBA uint8 array."""
    import numpy as np
    pymupdf = _import_pymupdf()
    doc = pymupdf.open(stream=raw, filetype='pdf')
    try:
        p = doc[min(max(int(page), 0), doc.page_count - 1)]
        pix = p.get_pixmap(dpi=int(dpi), alpha=True)
        arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
        if pix.n == 4:
            # MuPDF returns premultiplied alpha; matplotlib and the preview expect
            # straight alpha (otherwise translucent areas come out too dark).
            alpha = arr[..., 3:].astype(np.float32)
            rgb = np.where(alpha > 0, arr[..., :3] * (255.0 / np.maximum(alpha, 1.0)), 0.0)
            arr = np.concatenate([np.clip(np.rint(rgb), 0, 255).astype(np.uint8), arr[..., 3:]], axis=-1)
        return arr.copy()
    finally:
        doc.close()


def pdf_page_info(raw):
    """Return ``(page_count, [(width_pt, height_pt), ...])`` for a PDF (bytes)."""
    pymupdf = _import_pymupdf()
    doc = pymupdf.open(stream=raw, filetype='pdf')
    try:
        return doc.page_count, [(p.rect.width, p.rect.height) for p in doc]
    finally:
        doc.close()


def _read_pdf(item, base_dir, dpi):
    raw = item_bytes(item, base_dir)
    if raw is None:
        warnings.warn(f"plot_layout: PDF for {item.name!r} not found "
                      f"(path={item.path!r}); leaving it blank")
        return None
    try:
        return render_pdf_page(raw, item.page, dpi), {}
    except ImportError as e:
        warnings.warn(f"plot_layout: {e}; PDF {item.name!r} not shown")
        return None


def main(argv=None):
    """``python -m plot_layout.mpl layout.json out.pdf``: render a skeleton."""
    import argparse
    p = argparse.ArgumentParser(description='Render a plot_layout file with empty axes.')
    p.add_argument('layout')
    p.add_argument('output')
    p.add_argument('--dpi', type=float, default=None)
    args = p.parse_args(argv)
    render_skeleton(args.layout, args.output, dpi=args.dpi)


if __name__ == '__main__':
    main()
