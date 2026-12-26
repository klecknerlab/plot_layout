import pytest

from plot_layout.markup import parse_line, has_markup, split_math


@pytest.mark.parametrize('text, runs', [
    ('*(a)* overview', [('(a)', False, True), (' overview', False, False)]),
    ('**b** and *i*', [('b', True, False), (' and ', False, False), ('i', False, True)]),
    ('***both***', [('both', True, True)]),
    ('**bold *both***', [('bold ', True, False), ('both', True, True)]),
    ('*a **b** c*', [('a ', False, True), ('b', True, True), (' c', False, True)]),
    ('x*y*z', [('x', False, False), ('y', False, True), ('z', False, False)]),
    # stars that cannot open or close stay stars
    ('p < 0.05 *', [('p < 0.05 *', False, False)]),
    ('* p<0.05, ** p<0.01', [('* p<0.05, ** p<0.01', False, False)]),
    ('**', [('**', False, False)]),
    ('***a**', [('*', False, False), ('a', True, False)]),
    (r'a \*b\* c', [('a *b* c', False, False)]),
    # stars inside math are left alone
    ('$a*b*c$ *x*', [('$a*b*c$ ', False, False), ('x', False, True)]),
    ('', []),
])
def test_parse_line(text, runs):
    assert parse_line(text) == runs


def test_has_markup_and_split_math():
    assert not has_markup('plain\ntwo lines $x*y*$')
    assert has_markup('*a*') and has_markup(r'a \* b')
    assert split_math('v = $x^2$ m') == [('v = ', False), ('$x^2$', True), (' m', False)]
    assert split_math('costs $5') == [('costs $5', False)]   # unbalanced: no math


def test_to_latex():
    from plot_layout.markup import to_latex
    runs = parse_line(r'*(a)* \vec{v} **b**')
    assert to_latex(runs) == r'\textit{(a)} \vec{v} \textbf{b}'
    assert to_latex([('x', False, True)], bold=True) == r'\textbf{\textit{x}}'
