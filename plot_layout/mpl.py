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

from .model import Layout, AxesItem, ColorbarItem, TextItem, ImageItem, PdfItem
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


def resolve_font_files(style):
    """Font files matplotlib will use for ``style``: ``(regular_path, bold_path)``."""
    from matplotlib import font_manager as fm
    rc = {k: v for k, v in style_rcparams(style).items() if k.startswith('font.')}
    with mpl.rc_context(rc):
        # A list, not a bare string: a lone string is parsed as a fontconfig pattern.
        family = rc['font.family']
        prop = fm.FontProperties(family=[family] if isinstance(family, str) else list(family))
        regular = fm.findfont(prop)
        prop.set_weight('bold')
        bold = fm.findfont(prop)
    return regular, bold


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
    layout : plot_layout.model.Layout
    """

    def __init__(self, layout, fig, axes, base_dir=None, texts=None):
        self.layout = layout
        self.fig = fig
        self.axes = axes
        self.texts = texts or {}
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
        # Hide the raster stand-ins, let matplotlib write everything else.
        hidden = []
        for item in pdf_items:
            ax = self.axes.get(item.name)
            for art in ax.get_images() if ax is not None else []:
                if art.get_visible():
                    art.set_visible(False)
                    hidden.append(art)
        try:
            buf = io.BytesIO()
            kwargs['format'] = 'pdf'
            self.fig.savefig(buf, **kwargs)
        finally:
            for art in hidden:
                art.set_visible(True)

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
            texts[item.name] = fig.text(
                item.x / W, item.y / H, item.text,
                fontsize=item.size if item.size else style.font_size,
                ha=item.ha, va=item.va, rotation=item.rotation,
                rotation_mode='anchor', fontweight=item.weight, color=item.color)
            continue
        else:
            continue

        if item.id in labels:
            lx, ly = layout.panel_label_anchor(item)
            info['panel_label'] = fig.text(
                lx / W, ly / H, labels[item.id], ha='left', va='top',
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

    return FigureLayout(layout, fig, axes, base_dir, texts)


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
