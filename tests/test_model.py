import json

import pytest

from plot_layout.model import (Layout, AxesItem, ColorbarItem, TextItem, ImageItem, PdfItem,
                               format_panel_label)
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
