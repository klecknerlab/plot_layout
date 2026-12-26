"""LaTeX that typesets equations in a layout's font, to insert as PDF items.

For things the figure's own text can't do, such as colour inside an
equation: compile the equation with LaTeX (a standalone file, or LaTeXiT)
and insert the PDF, which comes in at its actual size.  These functions
write the preamble and font size that match the layout's text::

    python -m plot_layout.latex figure1.json [equation.tex]

LaTeX can't use most system fonts, so the closest LaTeX font is used: the one
matplotlib's usetex would pick (Helvetica for Arial, for example).  No Qt
here; matplotlib is only used to read its font lists.
"""

import os
import sys

__all__ = ['equation_preamble', 'equation_tex', 'latexit_settings']

#: Text font packages for the names in matplotlib's TexManager._font_preambles.
_TEXT_PACKAGES = {
    'times': r'\usepackage{mathptmx}',
    'palatino': r'\usepackage{mathpazo}',
    'new century schoolbook': r'\usepackage{newcent}',
    'bookman': r'\usepackage{bookman}',
    'charter': r'\usepackage{charter}',
    'zapf chancery': r'\usepackage{chancery}',
    'cursive': r'\usepackage{chancery}',
    'helvetica': r'\usepackage{helvet}',
    'avant garde': r'\usepackage{avant}',
    'courier': r'\usepackage{courier}',
}
_SANS = {'helvetica', 'avant garde', 'sans-serif', 'computer modern sans serif'}
_MONO = {'courier', 'monospace', 'computer modern typewriter'}
#: Text packages that also change the math font, and their text-only versions.
_TEXT_ONLY = {'times': r'\usepackage{times}', 'palatino': r'\usepackage{palatino}'}


def _style(obj):
    from .model import Layout, Style
    if isinstance(obj, Style):
        return obj
    if isinstance(obj, Layout):
        return obj.style
    return Layout.load(obj).style


def _font_name(style):
    from .mpl import tex_font_name
    return tex_font_name(style)


def _describe(style):
    name = _font_name(style)
    if name in ('serif', 'sans-serif', 'monospace', 'cursive') or name.startswith('computer modern'):
        font = 'Computer Modern' + (' Sans' if name in _SANS else ' Typewriter' if name in _MONO else '')
    else:
        font = name.title()
    return font


def equation_preamble(style, documentclass=r'\documentclass[border=0pt]{standalone}'):
    """Preamble lines (a string) whose fonts match the layout's text and math.

    ``style`` is a :class:`~plot_layout.model.Style`, a Layout or a layout
    file.  With the layout's *Use LaTeX* on, its own LaTeX preamble is used
    for the math, as matplotlib does.  Otherwise sans-serif math fonts
    (dejavusans, stixsans) become ``sfmath``.
    """
    style = _style(style)
    name = _font_name(style)
    sans_math = (not style.usetex) and style.mathtext_fontset in ('dejavusans', 'stixsans')
    lines = [documentclass, r'\usepackage{type1cm}   % Computer Modern at any size']
    pkg = _TEXT_PACKAGES.get(name)
    if pkg and name in _TEXT_ONLY and not style.usetex and style.mathtext_fontset in (
            'cm', 'dejavusans', 'stixsans'):
        pkg = _TEXT_ONLY[name]       # keep that math font out
    if pkg:
        lines.append(pkg)
    if name in _SANS:
        lines.append(r'\renewcommand{\familydefault}{\sfdefault}')
    elif name in _MONO:
        lines.append(r'\renewcommand{\familydefault}{\ttdefault}')
    if style.usetex:
        if style.latex_preamble.strip():
            lines.append('% The layout\'s own LaTeX preamble:')
            lines.append(style.latex_preamble.strip())
    elif sans_math:
        lines.append(r'\usepackage[helvet]{sfmath}   % sans-serif math'
                     if name == 'helvetica' else r'\usepackage{sfmath}   % sans-serif math')
    preamble = '\n'.join(lines)
    for pkg in ('amsmath', 'xcolor'):
        if '{%s}' % pkg not in preamble:
            lines.append(r'\usepackage{%s}' % pkg)
    return '\n'.join(lines)


def equation_tex(layout, body=r'$E = \textcolor{red}{m} c^2$'):
    """A complete standalone LaTeX file for one equation in the layout's font.

    Compile it with ``pdflatex`` and insert the PDF, unscaled.  Sizes are in ``bp`` (1/72 inch), matplotlib's point.
    """
    style = _style(layout)
    size = style.font_size
    return '\n'.join([
        f'% Equation in the font of the layout: {_describe(style)}, {size:g} pt.',
        '% Compile with pdflatex and insert the PDF into the layout (drop it on the',
        '% preview, or Insert > Image or PDF).  It comes in at its actual size: keep it.',
        equation_preamble(style),
        r'\begin{document}',
        rf'\fontsize{{{size:g}bp}}{{{1.2 * size:g}bp}}\selectfont',
        body,
        r'\end{document}',
        '',
    ])


def latexit_settings(layout):
    """``(preamble, font_size_pt)`` for LaTeXiT: paste the preamble into its
    preamble pane and set its font size to ``font_size_pt``."""
    style = _style(layout)
    return (equation_preamble(style, documentclass=r'\documentclass[10pt]{article}'),
            style.font_size)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ('-h', '--help'):
        print(__doc__.strip())
        return 0
    text = equation_tex(argv[0])
    if len(argv) > 1:
        with open(argv[1], 'w') as f:
            f.write(text)
        print(f'wrote {os.path.abspath(argv[1])}')
    else:
        sys.stdout.write(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
