import json

import pytest

from plot_layout.model import (Layout, AxesItem, ColorbarItem, TextItem, ImageItem, PdfItem,
                               ShapeItem, LineItem, format_panel_label)
from plot_layout.presets import load_presets, apply_preset


def make_layout():
    L = Layout(width=120, height=60)
    L.add(AxesItem(x=10, y=10, w=40, h=40, xlabel='x', xlim=[0, 2]))
    L.add(AxesItem(x=60, y=10, w=40, h=40, sharey='ax1'))
    L.add(ColorbarItem())
    L.add(TextItem(text='hi', size=9))
    L.add(ImageItem(data='abc', aspect=0.5))
    L.add(PdfItem(page=2))
    return L


def test_roundtrip():
    L = make_layout()
    d = L.to_dict()
    json.dumps(d)  # serializable
    L2 = Layout.from_dict(json.loads(json.dumps(d)))
    assert L2.to_dict() == d
    assert [type(i) for i in L2.items] == [type(i) for i in L.items]


def test_names_unique():
    L = make_layout()
    assert [i.name for i in L.items] == ['ax1', 'ax2', 'cbar1', 'text1', 'img1', 'pdf1']
    L.add(AxesItem(name='ax1'))
    assert L.items[-1].name == 'ax3'


def test_rename_updates_shares_and_rejects_duplicates():
    L = make_layout()
    ax1 = L.by_name('ax1')
    assert L.rename(ax1.id, 'main')
    assert L.by_name('ax2').sharey == 'main'
    assert not L.rename(ax1.id, 'ax2')
    assert not L.rename(ax1.id, '  ')
    L.remove(ax1.id)
    assert L.by_name('ax2').sharey == ''


def test_length_units_on_load():
    d = make_layout().to_dict()
    d['length_unit'] = 'cm'
    L = Layout.from_dict(d)
    assert L.width == pytest.approx(1200)
    assert L.items[0].x == pytest.approx(100)
    assert L.style.panel_label_dx == pytest.approx(-70)
    assert L.items[3].size == 9          # font sizes stay in points


def test_panel_labels():
    L = make_layout()
    labels = L.panel_labels()
    names = {L.get(k).name: v for k, v in labels.items()}
    assert names == {'ax1': 'a', 'ax2': 'b', 'img1': 'c', 'pdf1': 'd'}
    L.by_name('ax2').panel_label_text = 'X'
    names = {L.get(k).name: v for k, v in L.panel_labels().items()}
    assert names == {'ax1': 'a', 'ax2': 'X', 'img1': 'b', 'pdf1': 'c'}
    assert format_panel_label('(A)', 27) == '(AB)'
    ax = L.by_name('ax1')
    assert L.panel_label_anchor(ax) == (10 - 7, 50 + 2)
    ax.panel_label_corner = 'bottom right'
    ax.panel_label_dx = -1
    assert L.panel_label_anchor(ax) == (49, 12)


def test_future_version_rejected():
    d = make_layout().to_dict()
    d['version'] = 99
    with pytest.raises(ValueError):
        Layout.from_dict(d)


def test_unknown_fields_and_types_ignored():
    d = make_layout().to_dict()
    d['items'][0]['future_field'] = 1
    d['items'].append({'type': 'hologram'})
    L = Layout.from_dict(d)
    assert len(L.items) == 6


def test_presets():
    presets = load_presets()
    assert {'Nature', 'Science', 'PNAS', 'APS (Physical Review)'} <= set(presets)
    L = Layout(height=300)
    apply_preset(L, presets['Nature'], 'double column')
    assert L.width == 183 and L.height == 170 and L.preset == 'Nature'
    assert L.style.panel_label_format == 'a'


def test_arrow_outline_and_second_point():
    a = ShapeItem(x=0, y=0, dx=10, dy=0, width=2, head_width=6, head_length=4)
    kind, pts = a.outline()
    assert kind == 'polygon'
    assert pts == pytest.approx([(0, 1), (6, 1), (6, 3), (10, 0), (6, -3), (6, -1), (0, -1)])
    a.double_headed = True
    assert a.outline()[1][0] == pytest.approx((0, 0)) and (10, 0) in a.outline()[1]
    # The head is never longer than the arrow, nor narrower than the shaft.
    short = ShapeItem(x=5, y=5, dx=0, dy=2, width=4, head_width=1, head_length=10)
    xs = [p[0] for p in short.outline()[1]]
    assert min(xs) == pytest.approx(3) and max(xs) == pytest.approx(7)
    assert ShapeItem(dx=0, dy=0).outline()[1] == []
    # The second point is a property: setting it changes dx/dy, not the first point.
    a.x2, a.y2 = 3, 4
    assert (a.x, a.y, a.dx, a.dy) == (0, 0, 3, 4)


def test_other_shapes():
    box = ShapeItem(kind='box', x=10, y=20, dx=5, dy=-8)
    assert box.outline() == ('polygon', [(10, 20), (15, 20), (15, 12), (10, 12)])
    circle = ShapeItem(kind='circle', x=0, y=0, dx=6, dy=8)
    assert circle.outline() == ('circle', (3, 4), 5)
    star = ShapeItem(kind='star', x=0, y=-5, dx=0, dy=10, star_points=5)
    pts = star.outline()[1]
    assert len(pts) == 10
    assert pts[0] == pytest.approx((0, 5))            # a point aims at the second point
    radii = [(x ** 2 + y ** 2) ** 0.5 for x, y in pts]
    assert max(radii) == pytest.approx(5) and min(radii) == pytest.approx(5 * 0.381966, rel=1e-4)
    L = Layout()
    assert [L.add(ShapeItem(kind=k)).name for k in ('arrow', 'box', 'star', 'box')] == \
        ['arrow1', 'box1', 'star1', 'box2']


def test_shape_roundtrip_and_old_arrow_type():
    L = Layout()
    L.add(ShapeItem(x=25.4, y=12.7, dx=50.8, dy=0, width=2.54))
    d = L.to_dict()
    assert d['items'][0]['type'] == 'shape' and 'x2' not in d['items'][0]
    # A file written in inches is converted to mm on load.
    d['length_unit'] = 'in'
    for k in ('x', 'y', 'dx', 'dy', 'width', 'head_width', 'head_length'):
        d['items'][0][k] /= 25.4
    a = Layout.from_dict(d).items[0]
    assert (a.x, a.y, a.dx, a.width) == pytest.approx((25.4, 12.7, 50.8, 2.54))
    # Layouts saved when shapes were only arrows still load.
    d['items'][0]['type'] = 'arrow'
    a = Layout.from_dict(d).items[0]
    assert isinstance(a, ShapeItem) and a.kind == 'arrow'


def test_lines_points_and_units():
    item = LineItem(segments=[[0, 0, 10, 0], [0, 5, 10, 5]])
    assert item.get_points() == [(0, 0), (10, 0), (0, 5), (10, 5)]
    assert item.partner(2) == 3 and item.partner(1) == 0
    item.translate(1, 2)
    assert item.segments == [[1, 2, 11, 2], [1, 7, 11, 7]]
    item.set_points([(0, 0), (1, 1)])
    assert item.segments == [[0, 0, 1, 1]]
    L = Layout()
    L.add(LineItem(segments=[[25.4, 0, 50.8, 25.4]]))
    d = L.to_dict()
    d['length_unit'] = 'in'
    d['items'][0]['segments'] = [[1, 0, 2, 1]]
    assert Layout.from_dict(d).items[0].segments[0] == pytest.approx([25.4, 0, 50.8, 25.4])
