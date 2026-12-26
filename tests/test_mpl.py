import base64

import numpy as np
import pytest
import matplotlib

matplotlib.use('Agg')

import plot_layout as pl
from plot_layout import model as M
from matplotlib.figure import Figure
from plot_layout.model import Layout, AxesItem, ColorbarItem, TextItem, ImageItem, PdfItem
from plot_layout.mpl import missing_latex_tools


def layout_file(tmp_path, *items, **kw):
    L = Layout(width=kw.get('width', 100), height=kw.get('height', 60))
    for it in items:
        L.add(it)
    path = tmp_path / 'fig.json'
    L.save(path)
    return path


def test_axes_positions_exact(tmp_path):
    path = layout_file(tmp_path, AxesItem(x=10, y=5, w=40, h=30, xlim=[0, 5], ylabel='y'),
                       ColorbarItem(x=60, y=5, w=3, h=30, label='c'))
    fl = pl.load_layout(path)
    fig = fl.fig
    assert tuple(fig.get_size_inches()) == pytest.approx((100 / 25.4, 60 / 25.4))
    pos = fl['ax1'].get_position()
    assert (pos.x0 * 100, pos.y0 * 60, pos.width * 100, pos.height * 60) == pytest.approx((10, 5, 40, 30))
    assert fl['ax1'].get_xlim() == (0, 5)
    assert fl['ax1'].get_ylabel() == 'y'
    assert 'ax1' in fl and len(fl) == 2 and list(fl) == ['ax1', 'cbar1']
    im = fl['ax1'].imshow(np.zeros((3, 3)))
    cb = fl.colorbar(im, 'cbar1')
    assert cb.orientation == 'vertical'
    assert cb.ax.get_ylabel() == 'c'
    # The colorbar did not move or resize its axes.
    p = fl['cbar1'].get_position()
    assert (p.x0 * 100, p.width * 100) == pytest.approx((60, 3))
    import matplotlib.pyplot as plt
    plt.close(fig)


def test_style_applied(tmp_path):
    path = layout_file(tmp_path, AxesItem())
    L = Layout.load(path)
    L.style.tick_label_size = 5.5
    L.style.extra_rcparams = {'axes.grid': True}
    L.save(path)
    with matplotlib.rc_context():
        fl = pl.load_layout(path)
        assert matplotlib.rcParams['xtick.labelsize'] == 5.5
        assert matplotlib.rcParams['axes.grid'] is True
        assert matplotlib.rcParams['pdf.fonttype'] == 42
        import matplotlib.pyplot as plt
        plt.close(fl.fig)


def test_shared_and_hidden_ticklabels(tmp_path):
    path = layout_file(tmp_path, AxesItem(x=10, w=30, ylim=[0, 3]),
                       AxesItem(x=50, w=30, sharey='ax1', yticklabels=False))
    fl = pl.load_layout(path)
    assert fl['ax2'].get_ylim() == (0, 3)
    fl['ax1'].set_ylim(1, 2)
    assert fl['ax2'].get_ylim() == (1, 2)
    assert not fl['ax2'].yaxis.get_tick_params()['labelleft']
    import matplotlib.pyplot as plt
    plt.close(fl.fig)


def test_bbox_tight_refused(tmp_path):
    fl = pl.load_layout(layout_file(tmp_path, AxesItem()))
    with pytest.raises(ValueError):
        fl.savefig(tmp_path / 'x.png', bbox_inches='tight')


def test_image_item(tmp_path, small_png):
    data = base64.b64encode(small_png.read_bytes()).decode()
    path = layout_file(tmp_path, ImageItem(data=data, x=5, y=5, w=40, h=20),
                       ImageItem(path=str(small_png), embed=False))
    fl = pl.load_layout(path)
    assert fl['img1'].get_images()[0].get_array().shape == (20, 40, 3)
    assert fl['img2'].get_images()
    fl.savefig(tmp_path / 'out.png')


def test_missing_image_warns(tmp_path):
    path = layout_file(tmp_path, ImageItem(path='nope.png', embed=False))
    with pytest.warns(UserWarning):
        pl.load_layout(path)


def test_pdf_item_is_vector_in_pdf_output(tmp_path, small_pdf):
    pymupdf = pytest.importorskip('pymupdf')
    data = base64.b64encode(small_pdf.read_bytes()).decode()
    path = layout_file(tmp_path, AxesItem(), PdfItem(data=data, x=50, y=30, w=40, h=20))
    fl = pl.load_layout(path)
    assert fl['pdf1'].get_images()       # raster stand-in for screen / PNG
    out = tmp_path / 'out.pdf'
    fl.savefig(out)
    doc = pymupdf.open(out)
    page = doc[0]
    assert page.rect.width == pytest.approx(100 / 25.4 * 72, abs=0.01)
    # The inserted page's text is real text at the right place.
    hits = page.search_for('INSERTED')
    assert hits
    r = hits[0]
    H = 60 / 25.4 * 72
    cx, cy = (r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2
    assert 50 / 25.4 * 72 < cx < 90 / 25.4 * 72
    assert H - 50 / 25.4 * 72 < cy < H - 30 / 25.4 * 72
    # No raster image was written for it.
    assert not page.get_images()
    # The raster stand-in is visible again afterwards.
    assert fl['pdf1'].get_images()[0].get_visible()
    fl.savefig(tmp_path / 'out.png')


def test_render_skeleton_cli(tmp_path):
    path = layout_file(tmp_path, AxesItem(), ColorbarItem(), TextItem(text='$x^2$'))
    from plot_layout.mpl import main
    main([str(path), str(tmp_path / 'skel.png')])
    assert (tmp_path / 'skel.png').stat().st_size > 1000


def test_pdf_raster_has_straight_alpha():
    """MuPDF renders premultiplied alpha; translucent colours must not darken."""
    pytest.importorskip('pymupdf')
    import io
    from matplotlib.figure import Figure
    from matplotlib.patches import Rectangle
    from plot_layout.mpl import render_pdf_page
    fig = Figure(figsize=(1, 1))
    fig.patch.set_alpha(0)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.axis('off')
    ax.add_patch(Rectangle((0, 0), 1, 1, color='red', alpha=0.5))
    buf = io.BytesIO()
    fig.savefig(buf, format='pdf')
    r, g, b, a = render_pdf_page(buf.getvalue(), 0, 72)[36, 36]
    assert a == pytest.approx(127, abs=2)
    assert (r, g, b) == (255, 0, 0)


def _example_layout():
    L = M.Layout(width=120, height=50)
    L.add(M.AxesItem(name='trace', x=12, y=10, w=40, h=30, xlabel='t (s)'))
    L.add(M.AxesItem(name='image', x=60, y=10, w=30, h=30, sharey='trace', yticklabels=False))
    L.add(M.ColorbarItem(name='cbar', x=93, y=10, w=2.5, h=30, source='image'))
    L.add(M.ColorbarItem(name='free', x=105, y=10, w=2.5, h=30))
    L.add(M.TextItem(name='note', text='hello'))
    L.add(M.ShapeItem(name='pointer', x=100, y=45, dx=-8, dy=-6))
    L.add(M.ShapeItem(name='ring', kind='circle', fill=False, edge_width=1, x=20, y=20, dx=5, dy=0))
    L.add(M.LineItem(name='guides', segments=[[5, 5, 50, 5], [5, 8, 50, 8]], style='dashed'))
    return L


def test_colorbar_linked_to_axes():
    L = _example_layout()
    fl = pl.build_figure(L, fig=Figure())
    with pytest.raises(ValueError, match='no colour-mapped artist'):
        fl.colorbar('cbar')
    fl['image'].plot([0, 1], [0, 1])
    im = fl['image'].imshow(np.arange(6).reshape(2, 3), aspect='auto')
    fl['image'].scatter([0], [0])                     # no colour mapping: ignored
    fl['image'].contour(np.arange(6).reshape(2, 3), levels=[2.5])   # lines: not preferred
    cb = fl.colorbar('cbar')
    assert cb.mappable is im
    with pytest.raises(ValueError, match='not linked'):
        fl.colorbar('free')
    assert fl.colorbar('image', 'free').mappable is im   # an axes name works as the source
    assert fl.texts['note'].get_text() == 'hello'


def test_rename_and_remove_update_colorbar_source():
    L = _example_layout()
    L.rename(L.by_name('image').id, 'map')
    assert L.by_name('cbar').source == 'map'
    L.remove(L.by_name('map').id)
    assert L.by_name('cbar').source == ''


def _uncomment_examples(text):
    """Uncomment the example code lines of a generated template."""
    import re
    code = re.compile(r'^# (?:(?:ax|im|cb|fl|x|y|dy|data)\b|\s{4,})')
    return '\n'.join(line[2:] if code.match(line) else line for line in text.splitlines())


def test_template_runs(tmp_path):
    from plot_layout.template import make_template
    L = _example_layout()
    src = tmp_path / 'fig.json'
    L.save(src)
    script = tmp_path / 'scripts' / 'fig_plot.py'
    script.parent.mkdir()
    text = make_template(L, str(src), str(script))
    assert "HERE / '../fig.json'" in text
    for name in ('trace', 'image', 'cbar', 'free', 'note', 'pointer', 'ring', 'guides'):
        assert f'{name}:' in text
    compile(text, 'template', 'exec')
    for variant in (text, _uncomment_examples(text)):
        assert variant.count('\n') > 20
        exec(compile(variant, str(script), 'exec'), {'__file__': str(script), '__name__': '__main__'})
    assert (script.parent / 'fig.pdf').exists()


def test_notebook_template_runs_without_file(tmp_path, monkeypatch):
    from plot_layout.template import make_template
    L = _example_layout()
    src = tmp_path / 'fig.json'
    L.save(src)
    text = make_template(L, str(src), notebook=True)
    assert '__file__' not in text and repr(str(src)) in text
    monkeypatch.chdir(tmp_path.parent)          # a notebook's cwd is anywhere
    exec(compile(_uncomment_examples(text), 'cell', 'exec'), {'__name__': '__main__'})
    assert (tmp_path / 'fig.pdf').exists()


def _pixel(arr, layout, x, y, dpi):
    """RGB at (x, y) mm from the bottom left of a rendering at ``dpi``."""
    return tuple(int(v) for v in arr[int((layout.height - y) / 25.4 * dpi), int(x / 25.4 * dpi)][:3])


def test_arrow_is_drawn_in_mm(tmp_path):
    from matplotlib.colors import to_rgb
    L = M.Layout(width=80, height=40)
    L.add(M.AxesItem(x=5, y=5, w=70, h=30))     # the arrow goes over it
    L.add(M.ShapeItem(name='a', x=10, y=20, dx=40, dy=0, width=4, head_width=10, head_length=8,
                      color='#0000ff'))
    fl = pl.build_figure(L, fig=Figure())
    assert fl.shapes['a'].get_facecolor()[:3] == to_rgb('#0000ff')
    fl.savefig(tmp_path / 'a.png', dpi=254)       # 10 px per mm
    arr = plt_imread(tmp_path / 'a.png')
    blue, white = (0, 0, 255), (255, 255, 255)
    assert _pixel(arr, L, 30, 20, 254) == blue     # shaft, above the axes
    assert _pixel(arr, L, 30, 21.5, 254) == blue   # inside the 4 mm shaft
    assert _pixel(arr, L, 30, 23, 254) == white    # outside it
    assert _pixel(arr, L, 43, 24, 254) == blue     # the wide head
    assert _pixel(arr, L, 51, 20, 254) == white    # past the tip


def plt_imread(path):
    from PIL import Image
    return np.asarray(Image.open(path).convert('RGB'))


def test_pdf_output_keeps_arrows_text_and_drawings_above_pdf_items(tmp_path):
    pytest.importorskip('pymupdf')
    import io
    from plot_layout.mpl import render_pdf_page
    part = Figure(figsize=(2, 1))
    part.patch.set_facecolor('blue')            # an opaque PDF part
    buf = io.BytesIO()
    part.savefig(buf, format='pdf')
    L = M.Layout(width=80, height=40)
    L.add(M.AxesItem(name='below', x=20, y=5, w=20, h=30))
    L.add(M.PdfItem(name='part', x=30, y=10, w=40, h=20, aspect=0.5,
                    data=base64.b64encode(buf.getvalue()).decode()))
    L.add(M.ShapeItem(name='arrow', x=35, y=20, dx=30, dy=0, width=4, color='red'))
    fl = pl.build_figure(L, fig=Figure())
    fl['part'].plot([0.1, 0.9], [0.85, 0.85], color='lime', lw=4)   # drawn on the PDF item
    fl['below'].plot([0, 1], [0.5, 0.5], color='black', lw=20)      # an axes below it
    fl.savefig(tmp_path / 'out.pdf')
    arr = render_pdf_page((tmp_path / 'out.pdf').read_bytes(), 0, 254)
    assert _pixel(arr, L, 50, 20, 254) == (255, 0, 0)      # arrow over the PDF page
    assert _pixel(arr, L, 50, 27, 254) == (0, 255, 0)      # line drawn in the PDF's axes
    assert _pixel(arr, L, 35, 13, 254) == (0, 0, 255)      # PDF over the axes listed before it
    assert _pixel(arr, L, 25, 20, 254) == (0, 0, 0)        # that axes' line, outside the PDF
    # Everything is visible again afterwards.
    assert fl['part'].get_visible() and fl.shapes['arrow'].get_visible()


def test_rich_text_layout_and_output(tmp_path):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from plot_layout.richtext import RichText
    L = M.Layout(width=80, height=40)
    L.add(M.AxesItem(name='ax', panel_label_text='*(a)*'))
    L.add(M.TextItem(name='rich', x=10, y=30, text='*(b)* overview **bold**\nline $x*y$'))
    L.add(M.TextItem(name='plain', x=10, y=10, text='(b) overview bold'))
    fig = Figure()
    fl = pl.build_figure(L, fig=fig)
    r = FigureCanvasAgg(fig).get_renderer()
    rich, plain = fl.texts['rich'], fl.texts['plain']
    assert isinstance(rich, RichText) and isinstance(fl.panel_label('ax'), RichText)
    # Plain text is laid out by Text itself.
    ref = fig.text(0, 0, plain.get_text(), fontsize=plain.get_fontsize())
    assert plain.get_window_extent(r).width == pytest.approx(ref.get_window_extent(r).width)
    # Rich text: two lines, the first wider than plain text (bold), no stars drawn.
    rich.get_window_extent(r)
    texts = [t for t, *_ in rich._runs]
    assert texts == ['(b)', ' overview ', 'bold', 'line ', '$x*y$']
    styles = [(fp.get_style(), fp.get_weight()) for _, _, fp, *_ in rich._runs]
    assert styles[:3] == [('italic', 'normal'), ('normal', 'normal'), ('normal', 'bold')]
    assert rich.get_window_extent(r).height > 1.8 * plain.get_window_extent(r).height
    # Runs follow each other along the baseline.
    xs = [dx for *_, dx, dy in rich._runs[:3]]
    assert xs == sorted(xs) and len({round(dy, 6) for *_, dx, dy in rich._runs[:3]}) == 1
    # Changing the text later re-applies the markup.
    rich.set_text('plain now')
    rich.get_window_extent(r)
    assert rich._runs is None
    for ext in ('pdf', 'svg', 'png'):
        fl.savefig(tmp_path / f'out.{ext}')
    fl.text(40, 20, '**mm** position', ha='center')
    assert fl.fig.artists[-1].get_position() == pytest.approx((0.5, 0.5))


def test_shapes_and_lines_drawn_in_mm(tmp_path):
    L = M.Layout(width=80, height=40)
    L.add(M.ShapeItem(name='box', kind='box', x=5, y=5, dx=20, dy=10, color='#0000ff'))
    L.add(M.ShapeItem(name='ring', kind='circle', x=40, y=20, dx=20, dy=0, fill=False,
                      edge_width=2.835, edge_color='#ff0000'))     # 1 mm wide outline
    L.add(M.ShapeItem(name='star', kind='star', x=70, y=5, dx=0, dy=10, color='#00ff00'))
    L.add(M.LineItem(name='lines', segments=[[5, 30, 30, 30], [5, 35, 30, 35]], width=2.835,
                     color='#ff00ff'))
    fl = pl.build_figure(L, fig=Figure())
    assert set(fl.shapes) == {'box', 'ring', 'star'} and list(fl.lines) == ['lines']
    fl.savefig(tmp_path / 's.png', dpi=254)
    arr = plt_imread(tmp_path / 's.png')
    px = lambda x, y: _pixel(arr, L, x, y, 254)
    assert px(15, 10) == (0, 0, 255) and px(26, 10) == (255, 255, 255)
    assert px(40, 20) == (255, 0, 0) and px(50, 30) == (255, 0, 0)   # on the ring
    assert px(50, 20) == (255, 255, 255)                             # outline only
    assert px(70, 10) == (0, 255, 0)                                 # star centre
    assert px(10, 30) == (255, 0, 255) and px(10, 35) == (255, 0, 255)
    assert px(10, 32.5) == (255, 255, 255)


def test_usetex_style_and_fonts():
    from plot_layout.mpl import style_rcparams, tex_font_name, resolve_font_files
    s = M.Style()
    assert style_rcparams(s)['text.usetex'] is False and 'text.latex.preamble' not in style_rcparams(s)
    s.usetex = True
    rc = style_rcparams(s)
    assert rc['text.usetex'] is True and 'amsmath' in rc['text.latex.preamble']
    assert tex_font_name(s) == 'helvetica'          # Arial is unknown to LaTeX, Helvetica is
    s.font_family, s.font_names = 'serif', 'Times New Roman, Times'
    assert tex_font_name(s) == 'times'
    s.font_names = 'Computer Modern Roman'
    assert tex_font_name(s) == 'computer modern roman'
    assert resolve_font_files(s)[0].endswith('cmr10.ttf')   # previewed with the bundled CM


def test_usetex_weight_becomes_latex():
    from plot_layout.richtext import RichText
    t = RichText(0, 0, 'a', fontweight='bold', usetex=True)
    assert t._preprocess_math('(a)') == (r'\textbf{(a)}', 'TeX')
    t = RichText(0, 0, 'a', usetex=True)
    assert t._preprocess_math('x $y$') == ('x $y$', 'TeX')


@pytest.mark.skipif(bool(missing_latex_tools()), reason='needs LaTeX and dvipng')
def test_usetex_rich_text_is_chained(tmp_path):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    L = M.Layout(width=80, height=40)
    L.style.usetex = True
    L.add(M.AxesItem(name='ax'))
    L.add(M.TextItem(name='rich', x=10, y=30, text=r'**a** b $\vec{v}$'))
    with matplotlib.rc_context():
        fig = Figure()
        fl = pl.build_figure(L, fig=fig)
        r = FigureCanvasAgg(fig).get_renderer()
        rich = fl.texts['rich']
        w = rich.get_window_extent(r).width
        # One TeX string per run, with the space between them kept.
        assert [t for t, *_ in rich._runs] == [r'\textbf{a}', r'b $\vec{v}$']
        assert all(m == 'TeX' for _, m, *_ in rich._runs)
        ref = fig.text(0, 0, r'\textbf{a} b $\vec{v}$', usetex=True, fontsize=rich.get_fontsize())
        assert w == pytest.approx(ref.get_window_extent(r).width, abs=1.0)
        for ext in ('pdf', 'png'):
            fl.savefig(tmp_path / f'out.{ext}')
