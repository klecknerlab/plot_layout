"""Generate a starter Python script for a layout.

The script loads the layout and lists every item with commented-out examples
of what to do with it, so that new users see how the pieces fit together::

    python -m plot_layout.template figure1.json            # writes figure1_plot.py
    python -m plot_layout.template figure1.json -o -       # print it
    python -m plot_layout.template figure1.json --notebook -o -   # for a Jupyter cell

A script finds the layout relative to its own file (``__file__``); the
notebook version, which has no ``__file__``, uses the layout's absolute path.

The generated script runs as is (it saves the figure with empty axes); the
user uncomments and edits the lines they need.  No Qt, no matplotlib here.
"""

import os

from .model import (Layout, AxesItem, ColorbarItem, TextItem, ImageItem, PdfItem, ShapeItem,
                    LineItem)
from .units import from_mm

RULE = 76


def default_script_path(layout_path):
    return os.path.splitext(layout_path)[0] + '_plot.py'


def _header(title):
    line = f'# --- {title} '
    return line + '-' * max(3, RULE - len(line))


def _size(layout, item):
    unit = layout.display_unit
    return f'{from_mm(item.w, unit):.3g} x {from_mm(item.h, unit):.3g} {unit}'


def _layout_ref(layout_path, script_path):
    """Python expression for the layout file, relative to the script when possible."""
    if layout_path is None:
        return "HERE / 'figure.json'   # save the layout and fix this path", 'figure'
    stem = os.path.splitext(os.path.basename(layout_path))[0]
    if script_path is None:
        return f'HERE / {os.path.basename(layout_path)!r}', stem
    script_dir = os.path.dirname(os.path.abspath(script_path))
    try:
        rel = os.path.relpath(os.path.abspath(layout_path), script_dir)
    except ValueError:        # different drives on Windows
        return repr(os.path.abspath(layout_path)), stem
    return f'HERE / {rel.replace(os.sep, "/")!r}', stem


def _axes_block(layout, item, labels, sources):
    lines = []
    desc = f'{item.name}: axes, {_size(layout, item)}'
    if item.id in labels:
        desc += f', panel {labels[item.id]}'
    lines.append(_header(desc))
    preset = []
    for attr, what in (('xlabel', 'x label'), ('ylabel', 'y label'), ('title', 'title')):
        if getattr(item, attr):
            preset.append(f'{what} {getattr(item, attr)!r}')
    for attr, what in (('xlim', 'x limits'), ('ylim', 'y limits')):
        if getattr(item, attr):
            preset.append(f'{what} {tuple(getattr(item, attr))}')
    for attr, what in (('xscale', 'x scale'), ('yscale', 'y scale')):
        if getattr(item, attr) != 'linear':
            preset.append(f'{what} {getattr(item, attr)!r}')
    if item.sharex:
        preset.append(f'shares x with {item.sharex!r}')
    if item.sharey:
        preset.append(f'shares y with {item.sharey!r}')
    if not item.xticklabels:
        preset.append('x tick labels hidden')
    if not item.yticklabels:
        preset.append('y tick labels hidden')
    if preset:
        lines.append('# Already set by the layout: ' + '; '.join(preset) + '.')
    lines.append(f'ax = fl[{item.name!r}]')

    cbars = sources.get(item.name, [])
    if cbars:
        names = ', '.join(repr(c) for c in cbars)
        lines += [
            f'# Its colour scale is shown by colorbar {names}.',
            "# Keep aspect='auto': the default ('equal') shrinks the axes inside its box",
            '# to make square pixels, so it would no longer line up with the layout.',
            "# im = ax.imshow(data, aspect='auto', origin='lower', cmap='viridis',",
            '#                extent=(0, 10, 0, 5), vmin=None, vmax=None)',
            "# im = ax.pcolormesh(data, cmap='viridis')     # or pcolormesh(X, Y, data)",
            "# ax.contour(data, levels=[0.5], colors='k', linewidths=0.5)",
        ]
    else:
        lines += [
            "# ax.plot(x, y, label='data')",
            "# ax.errorbar(x, y, yerr=dy, fmt='o', label='measured')",
            "# ax.fill_between(x, y - dy, y + dy, alpha=0.3, lw=0)",
            '# ax.legend(frameon=False)',
        ]
    # Suggest labels only where tick labels show (inner panels usually have none).
    if not item.xlabel and item.xticklabels:
        lines.append("# ax.set_xlabel('$x$ (mm)')        # or set it in the layout")
    if not item.ylabel and item.yticklabels:
        lines.append("# ax.set_ylabel('$y$ (mm)')")
    if not item.xlim and not item.sharex:
        lines.append('# ax.set_xlim(0, 1)')
    if not item.ylim and not item.sharey:
        lines.append('# ax.set_ylim(0, 1)')
    if not cbars:
        lines.append('# ax.set_xticks([0, 0.5, 1])')
    return lines


def _colorbar_block(layout, item, names):
    lines = [_header(f'{item.name}: colorbar, {_size(layout, item)}, {item.orientation}')]
    if item.label:
        lines.append(f'# Label {item.label!r} is set by the layout.')
    if item.source and item.source in names:
        lines += [
            f'# Linked to {item.source!r}: this uses the image/mesh drawn last in it',
            f'# (contour lines are skipped), so draw that first.',
            f'# cb = fl.colorbar({item.name!r})',
            f"# cb = fl.colorbar({item.name!r}, ticks=[0, 0.5, 1], extend='max')",
        ]
    else:
        lines += [
            '# Not linked to an axes, so pass the image/mesh it shows. (Or choose',
            "# \"Colour scale from\" in the colorbar's tab; then fl.colorbar(name) is enough.)",
            f'# cb = fl.colorbar(im, {item.name!r})       # im = ax.imshow(...), pcolormesh(...), ...',
        ]
    if not item.label:
        lines.append("# cb.set_label('intensity (a.u.)')")
    return lines


def make_template(layout, layout_path=None, script_path=None, notebook=False):
    """Return the text of a starter plotting script for ``layout``.

    ``layout`` is a :class:`Layout` or a path to a layout file.
    ``layout_path`` is where the layout is saved and ``script_path`` where the
    script will be written; the script refers to the layout relative to itself.
    With ``notebook=True`` the code is meant for a Jupyter cell instead: it
    uses the layout's absolute path and ``script_path`` is ignored.
    """
    if not isinstance(layout, Layout):
        layout_path = layout_path or os.fspath(layout)
        layout = Layout.load(layout_path)
    if notebook:
        if layout_path:
            stem = os.path.splitext(os.path.basename(layout_path))[0]
            layout_line = f'LAYOUT = Path({os.path.abspath(layout_path)!r})'
        else:
            stem = 'figure'
            layout_line = "LAYOUT = Path('figure.json')   # save the layout and fix this path"
        ref, out_dir = 'LAYOUT', 'LAYOUT.parent'
    else:
        ref, stem = _layout_ref(layout_path, script_path)
        out_dir = 'HERE'
    labels = layout.panel_labels()
    names = {item.name for item in layout.items}
    sources = {}
    for item in layout.items:
        if isinstance(item, ColorbarItem) and item.source:
            sources.setdefault(item.source, []).append(item.name)

    title = os.path.basename(layout_path) if layout_path else 'a plot_layout layout'
    intro = [
        'Generated by plot_layout as a starting point: uncomment and edit the lines',
        'you need.  Positions, sizes, fonts and line widths come from the layout',
        'file; change those in the layout editor rather than here.',
    ]
    if notebook:
        lines = [f'# Plotting code for {title}.', '#'] + ['# ' + t for t in intro]
    else:
        lines = [f'"""Plotting script for {title}.', ''] + intro + ['"""']
    lines += [
        'from pathlib import Path',
        '',
        'import numpy as np',
        'import plot_layout as pl',
        '',
        layout_line if notebook else 'HERE = Path(__file__).resolve().parent',
        '',
        "# Sets matplotlib's rcParams from the layout and creates the figure and axes.",
        '# The matplotlib Figure is fl.fig, and fl[name] is the axes of an item.',
        f'fl = pl.load_layout({ref})',
        '',
        '# Example data, to try things out:',
        '# x = np.linspace(0, 10, 200)',
        '# y = np.sin(x)',
        '# dy = 0.1 + 0.05 * np.cos(x)',
        '# data = np.random.default_rng(0).random((50, 80))',
    ]

    # Draw axes first (colorbars need their images), then the rest in layout order.
    ordered = [i for i in layout.items if isinstance(i, AxesItem)] + \
              [i for i in layout.items if not isinstance(i, AxesItem)]
    has_text = False
    for item in ordered:
        lines.append('')
        if isinstance(item, AxesItem):
            lines += _axes_block(layout, item, labels, sources)
        elif isinstance(item, ColorbarItem):
            lines += _colorbar_block(layout, item, names)
        elif isinstance(item, ImageItem):
            kind = 'PDF page' if isinstance(item, PdfItem) else 'image'
            desc = f'{item.name}: {kind}, {_size(layout, item)}'
            if item.id in labels:
                desc += f', panel {labels[item.id]}'
            lines.append(_header(desc))
            if isinstance(item, PdfItem):
                lines.append("# Placed by the layout.  fl.savefig('....pdf') inserts it as vector graphics;")
                lines.append('# other formats (and the screen) show a raster copy.  You can draw on top of it:')
            else:
                lines.append('# Placed by the layout; nothing to do.  You can draw on top of it:')
            lines.append(f"# fl[{item.name!r}].annotate('feature', xy=(0.5, 0.5), xytext=(0.7, 0.8),")
            lines.append(f"#     arrowprops=dict(arrowstyle='->'))   # coordinates 0-1 across the {kind}")
        elif isinstance(item, ShapeItem):
            lines.append(_header(f'{item.name}: {item.kind}'))
            patch = 'Circle' if item.kind == 'circle' else 'Polygon'
            lines.append(f'# Drawn by the layout, above all axes.  It is a matplotlib {patch}:')
            lines.append(f"# fl.shapes[{item.name!r}].set_facecolor('C0')")
        elif isinstance(item, LineItem):
            n = len(item.segments)
            lines.append(_header(f'{item.name}: {n} line{"s" if n != 1 else ""}'))
            lines.append('# Drawn by the layout, above all axes.  It is a matplotlib LineCollection:')
            lines.append(f"# fl.lines[{item.name!r}].set_color('C0')")
        elif isinstance(item, TextItem):
            has_text = True
            lines.append(_header(f'{item.name}: text'))
            lines.append(f'# fl.texts[{item.name!r}].set_text({item.text!r})')
            lines.append(f"# fl.texts[{item.name!r}].set_color('C0')")

    lines.append('')
    lines.append(_header('panel labels, extra text'))
    labelled = [i for i in layout.items if i.id in labels]
    if labelled:
        first = labelled[0]
        lines.append('# Panel labels are set in the layout; to change one here:')
        lines.append(f"# fl.panel_label({first.name!r}).set_text('*A*')    # *italic*, **bold**")
    lines.append('# Text at a position in mm from the bottom left of the figure (*italic* and')
    lines.append('# **bold** work here and in text items and panel labels):')
    lines.append("# fl.text(10, 10, '**note:** *see text*')")
    if not has_text:
        lines.append('# (Or add a text item in the layout editor.)')

    lines += [
        '',
        _header('save'),
        '# Always save with fl.savefig (not plt.savefig or bbox_inches="tight"):',
        '# the layout defines the page size, and PDF items are only inserted here.',
    ]
    if notebook:
        lines += ['# Jupyter also shows the figure below the cell (cropped for display only;',
                  '# the saved file has the size from the layout).']
    lines += [
        f'fl.savefig({out_dir} / {stem + ".pdf"!r})',
        f'# fl.savefig({out_dir} / {stem + ".png"!r}, dpi=600)',
        '',
    ]
    return '\n'.join(lines)


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(description='Write a starter plotting script for a layout.')
    p.add_argument('layout')
    p.add_argument('-o', '--output', help='script path (default: <layout>_plot.py; - prints it)')
    p.add_argument('-f', '--force', action='store_true', help='overwrite an existing script')
    p.add_argument('--notebook', action='store_true',
                   help='code for a Jupyter cell (absolute layout path, no __file__)')
    args = p.parse_args(argv)
    out = args.output or default_script_path(args.layout)
    if out == '-':
        print(make_template(args.layout, args.layout, notebook=args.notebook), end='')
        return 0
    if os.path.exists(out) and not args.force:
        p.error(f'{out} exists (use --force to overwrite)')
    with open(out, 'w') as f:
        f.write(make_template(args.layout, args.layout, out, notebook=args.notebook))
    print(f'wrote {out}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
