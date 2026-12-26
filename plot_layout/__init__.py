"""plot_layout: lay out publication figures in physical units.

The GUI (``python -m plot_layout``) writes a JSON layout file; this package
turns it into a matplotlib figure::

    import plot_layout as pl
    fl = pl.load_layout('figure1.json')
    fl['ax1'].plot(x, y)
    fl.savefig('figure1.pdf')

Importing this package does not import Qt, and matplotlib is only imported
when one of the figure functions is used.
"""

from .model import (Layout, Style, AxesItem, ColorbarItem, TextItem, ImageItem, PdfItem,
                    ShapeItem, LineItem, FORMAT_VERSION)

__version__ = '0.1.0'

_MPL_NAMES = {'load_layout', 'build_figure', 'FigureLayout', 'colorbar', 'apply_style',
              'style_context', 'style_rcparams', 'panel_label', 'render_skeleton', 'RichText'}

__all__ = ['Layout', 'Style', 'AxesItem', 'ColorbarItem', 'TextItem', 'ImageItem',
           'PdfItem', 'ShapeItem', 'LineItem', 'FORMAT_VERSION'] + sorted(_MPL_NAMES)


def __getattr__(name):
    if name in _MPL_NAMES:
        from . import mpl
        return getattr(mpl, name)
    raise AttributeError(f"module 'plot_layout' has no attribute {name!r}")
