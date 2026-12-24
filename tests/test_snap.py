import pytest

from plot_layout.model import Layout, AxesItem, ImageItem, TextItem
from plot_layout.gui.snap import SnapSettings, Snapper, drag_geometry


def setup(**snap):
    L = Layout(width=100, height=60)
    a = L.add(AxesItem(x=10, y=10, w=30, h=30))
    b = L.add(AxesItem(x=55.3, y=12.2, w=20, h=20))
    s = SnapSettings(**{'to_grid': False, **snap})
    # 10 px/mm and 6 px tolerance -> 0.6 mm snap distance
    return L, a, b, Snapper(L, b.id, s, px_per_mm=10, round_fn=lambda v: round(v, 1))


def test_move_snaps_to_edges_and_reports_guides():
    L, a, b, sn = setup()
    sn.begin()
    x, y, w, h = drag_geometry(b, 'move', (b.x, b.y, b.w, b.h), -15.0, -2.0, sn)
    # left edge 40.3 is within 0.6 mm of a's right edge (40); bottom 10.2 -> a's bottom (10)
    assert (x, y, w, h) == pytest.approx((40.0, 10.0, 20, 20))
    # After snapping, b's centre (50) and top (30) also line up with the page centre.
    assert {(g.axis, g.label) for g in sn.guides} == {
        ('x', 'ax1 right'), ('x', 'page centre'), ('y', 'ax1 bottom'), ('y', 'page centre')}


def test_centre_snaps_to_page_centre():
    L, a, b, sn = setup()
    sn.begin()
    x, *_ = drag_geometry(b, 'move', (b.x, b.y, b.w, b.h), -15.1, 0.0, sn)
    # centre 50.2 -> page centre 50
    assert x == pytest.approx(40.0)
    # one shift lines up both the left edge and the centre: both guides shown
    assert {g.label for g in sn.guides if g.axis == 'x'} == {'ax1 right', 'page centre'}


def test_no_snap_outside_tolerance_rounds():
    L, a, b, sn = setup()
    sn.begin()
    x, y, *_ = drag_geometry(b, 'move', (b.x, b.y, b.w, b.h), 3.04, 5.0, sn)
    assert x == pytest.approx(58.3) and y == pytest.approx(17.2)
    assert sn.guides == []


def test_resize_matches_width_of_other_item():
    L, a, b, sn = setup()
    sn.begin()
    # right edge from 75.3 to 85.0: width 29.7, within tolerance of a's width 30
    x, y, w, h = drag_geometry(b, 'r', (b.x, b.y, b.w, b.h), 9.7, 0.0, sn)
    assert w == pytest.approx(30.0) and x == pytest.approx(55.3)
    assert sn.guides[0].label == 'width of ax1'


def test_resize_left_edge_keeps_right_edge():
    L, a, b, sn = setup()
    sn.begin()
    x, y, w, h = drag_geometry(b, 'l', (b.x, b.y, b.w, b.h), -15.1, 0.0, sn)
    assert x == pytest.approx(40.0) and x + w == pytest.approx(75.3)


def test_grid_and_disable():
    L, a, b, sn = setup(to_items=False, to_grid=True, grid_mm=2.5)
    sn.begin()
    x, y, *_ = drag_geometry(b, 'move', (b.x, b.y, b.w, b.h), 1.0, 1.0, sn)
    assert (x, y) == pytest.approx((57.5, 12.5))
    sn.begin(disabled=True)       # Alt held: plain rounding only
    x, y, *_ = drag_geometry(b, 'move', (b.x, b.y, b.w, b.h), 1.0, 1.0, sn)
    assert (x, y) == pytest.approx((56.3, 13.2))


def test_locked_aspect_image_follows_snapped_width():
    L = Layout(width=100, height=60)
    a = L.add(AxesItem(x=10, y=10, w=30, h=30))
    img = L.add(ImageItem(x=50, y=10, w=20, h=10, aspect=0.5))
    sn = Snapper(L, img.id, SnapSettings(to_grid=False), 10, lambda v: round(v, 1))
    sn.begin()
    x, y, w, h = drag_geometry(img, 'r', (img.x, img.y, img.w, img.h), 9.8, 0.0, sn)
    assert w == pytest.approx(30.0) and h == pytest.approx(15.0)
    assert all(g.axis == 'x' for g in sn.guides)


def test_text_point_snaps():
    L = Layout(width=100, height=60)
    L.add(AxesItem(x=10, y=10, w=30, h=30))
    t = L.add(TextItem(x=20, y=50))
    sn = Snapper(L, t.id, SnapSettings(to_grid=False), 10, lambda v: round(v, 1))
    sn.begin()
    assert drag_geometry(t, 'move', (t.x, t.y), -9.7, 0.0, sn) == pytest.approx((10.0, 50.0))
