import shutil
import subprocess

import pytest

from plot_layout.model import Style, Layout
from plot_layout.latex import equation_preamble, equation_tex, latexit_settings, main


def test_preamble_matches_style():
    p = equation_preamble(Style())                       # Arial/Helvetica, sans math
    assert r'\usepackage{helvet}' in p and r'\sfdefault' in p and '[helvet]{sfmath}' in p
    assert r'\usepackage{xcolor}' in p and r'\usepackage{amsmath}' in p
    p = equation_preamble(Style(font_family='serif', font_names='Times New Roman, Times',
                                mathtext_fontset='stix'))
    assert r'\usepackage{mathptmx}' in p and 'sfmath' not in p
    p = equation_preamble(Style(font_family='serif', font_names='DejaVu Serif', mathtext_fontset='cm'))
    assert 'helvet' not in p and 'mathptmx' not in p and r'\sfdefault' not in p   # Computer Modern
    # With usetex, the layout's own preamble decides the math, as in matplotlib.
    p = equation_preamble(Style(usetex=True, latex_preamble=r'\usepackage{siunitx}'))
    assert r'\usepackage{siunitx}' in p and 'sfmath' not in p


def test_document_and_latexit(tmp_path, capsys):
    L = Layout()
    L.style.font_size = 8
    tex = equation_tex(L, r'$x$')
    assert r'\fontsize{8bp}{9.6bp}\selectfont' in tex and '$x$' in tex
    assert tex.startswith('% Equation in the font of the layout: Helvetica, 8 pt.')
    pre, size = latexit_settings(L)
    assert size == 8 and pre.startswith(r'\documentclass[10pt]{article}')
    path = tmp_path / 'fig.json'
    L.save(path)
    main([str(path), str(tmp_path / 'eq.tex')])
    assert (tmp_path / 'eq.tex').read_text().startswith('% Equation')


@pytest.mark.skipif(shutil.which('pdflatex') is None, reason='needs pdflatex')
def test_compiled_equation_has_the_figure_font_size(tmp_path):
    pymupdf = pytest.importorskip('pymupdf')
    (tmp_path / 'eq.tex').write_text(equation_tex(Style(), r'H $\textcolor{red}{u} = \vec{v}$'))
    subprocess.run(['pdflatex', '-interaction=nonstopmode', 'eq.tex'], cwd=tmp_path,
                   capture_output=True, check=True)
    page = pymupdf.open(tmp_path / 'eq.pdf')[0]
    spans = [s for b in page.get_text('dict')['blocks'] for ln in b['lines'] for s in ln['spans']]
    h = next(s for s in spans if s['text'].startswith('H'))
    assert h['size'] == pytest.approx(7.0, abs=0.01) and 'Nimbus' in h['font']   # Helvetica clone
