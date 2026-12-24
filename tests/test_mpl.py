import base64

import numpy as np
import pytest
import matplotlib

matplotlib.use('Agg')

import plot_layout as pl
from plot_layout import model as M
from matplotlib.figure import Figure
from plot_layout.model import Layout, AxesItem, ColorbarItem, TextItem, ImageItem, PdfItem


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
    for name in ('trace', 'image', 'cbar', 'free', 'note'):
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
