import sys
import pytest

pytest.importorskip('PyQt5', reason='GUI tests need PyQt5')

from plot_layout.gui.qt import QtCore, QtWidgets, Qt  # noqa: E402
from plot_layout import model as M  # noqa: E402

QTest = pytest.importorskip('PyQt5.QtTest').QTest


@pytest.fixture(scope='module')
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def win(app):
    from plot_layout.gui.main_window import MainWindow
    w = MainWindow()
    w.resize(1200, 800)
    w.show()
    app.processEvents()
    w.view.fit()
    app.processEvents()
    yield w
    w.doc.undo_stack.setClean()
    w.close()


def drag(widget, p0, p1, steps=4):
    """Press at p0, move to p1 with the button held, release (QTest.mouseMove
    does not carry button state in Qt5)."""
    from plot_layout.gui.qt import QtGui
    QTest.mousePress(widget, Qt.LeftButton, Qt.NoModifier, p0)
    for i in range(1, steps + 1):
        pt = p0 + (p1 - p0) * (i / steps)
        ev = QtGui.QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(pt), Qt.NoButton,
                               Qt.LeftButton, Qt.NoModifier)
        QtWidgets.QApplication.sendEvent(widget, ev)
    QTest.mouseRelease(widget, Qt.LeftButton, Qt.NoModifier, p1)


def form_widget(tab, label_text, cls):
    """Find the editor next to a form label."""
    for lay in tab.form.findChildren(QtWidgets.QFormLayout):
        for row in range(lay.rowCount()):
            lab = lay.itemAt(row, QtWidgets.QFormLayout.LabelRole)
            fld = lay.itemAt(row, QtWidgets.QFormLayout.FieldRole)
            if lab and fld and isinstance(lab.widget(), QtWidgets.QLabel) \
                    and lab.widget().text() == label_text and isinstance(fld.widget(), cls):
                return fld.widget()
    raise LookupError(label_text)


def test_add_select_delete_undo(win):
    ax = win.add_item(M.AxesItem)
    assert win.tabs.count() == 2
    assert win.tabs.currentWidget().item_id == ax.id
    assert win.scene.selected == ax.id
    win.delete_item()
    assert win.tabs.count() == 1
    win.doc.undo_stack.undo()
    assert win.tabs.count() == 2 and win.doc.layout.items[0].name == 'ax1'


def test_drag_moves_item(win, app):
    ax = win.add_item(M.AxesItem)
    x0, y0, w0, h0 = ax.x, ax.y, ax.w, ax.h
    g = win.scene.gfx[ax.id]
    center = g._hit.center()
    vp = win.view.viewport()
    p0 = win.view.mapFromScene(center)
    p1 = win.view.mapFromScene(center + QtCore.QPointF(10, -5))   # 10 mm right, 5 mm up
    drag(vp, p0, p1)
    app.processEvents()
    moved = win.doc.layout.get(ax.id)
    assert moved.x == pytest.approx(x0 + 10, abs=0.3)
    assert moved.y == pytest.approx(y0 + 5, abs=0.3)
    assert (moved.w, moved.h) == (w0, h0)
    win.doc.undo_stack.undo()
    assert win.doc.layout.get(ax.id).x == pytest.approx(x0)


def test_length_field_in_inches(win, app):
    ax = win.add_item(M.AxesItem)
    w0 = ax.w
    win.set_unit('in')
    tab = win.item_tabs[ax.id]
    w_edit = form_widget(tab, 'Width', QtWidgets.QDoubleSpinBox)
    assert w_edit.suffix() == ' in'
    assert w_edit.value() == pytest.approx(w0 / 25.4, abs=1e-3)
    w_edit.setValue(1.5)
    assert win.doc.layout.get(ax.id).w == pytest.approx(38.1)
    # two quick edits of the same field merge into one undo step
    w_edit.setValue(1.75)
    win.doc.undo_stack.undo()
    assert win.doc.layout.get(ax.id).w == pytest.approx(w0)


def test_rename_and_share(win):
    a1 = win.add_item(M.AxesItem)
    a2 = win.add_item(M.AxesItem)
    tab2 = win.item_tabs[a2.id]
    share = form_widget(tab2, 'Share x with', QtWidgets.QComboBox)
    share.setCurrentIndex(share.findData('ax1'))
    assert win.doc.layout.get(a2.id).sharex == 'ax1'
    name = form_widget(win.item_tabs[a1.id], 'Name', QtWidgets.QLineEdit)
    name.setText('main')
    name.editingFinished.emit()
    assert win.doc.layout.get(a2.id).sharex == 'main'
    assert win.tabs.tabText(1) == 'main'
    # duplicate names are rejected and the field reverts
    name.setText('ax2')
    name.editingFinished.emit()
    assert win.doc.layout.get(a1.id).name == 'main'
    assert name.text() == 'main'


def test_reorder_relabels(win):
    a1 = win.add_item(M.AxesItem)
    a2 = win.add_item(M.AxesItem)
    labels = win.doc.layout.panel_labels()
    assert (labels[a1.id], labels[a2.id]) == ('a', 'b')
    win.tabs.tabBar().moveTab(2, 1)
    labels = win.doc.layout.panel_labels()
    assert (labels[a1.id], labels[a2.id]) == ('b', 'a')
    # The figure tab cannot be moved away from the front.
    win.tabs.tabBar().moveTab(0, 2)
    assert win.tabs.widget(0) is win.figure_tab


def test_preset_and_style(win):
    from plot_layout.gui.tabs import PresetBox
    pbox = win.figure_tab.form.findChildren(PresetBox)[0]
    pbox.journal.setCurrentText('Science')
    pbox.width_choice.setCurrentIndex(1)
    pbox.apply.click()
    L = win.doc.layout
    assert L.preset == 'Science' and L.width == 121
    assert L.style.panel_label_format == 'A'
    win.doc.undo_stack.undo()
    assert win.doc.layout.width == 89


def test_colorbar_orientation_swaps_box(win):
    cb = win.add_item(M.ColorbarItem)
    combo = form_widget(win.item_tabs[cb.id], 'Orientation', QtWidgets.QComboBox)
    combo.setCurrentIndex(combo.findData('horizontal'))
    c = win.doc.layout.get(cb.id)
    assert c.orientation == 'horizontal' and c.w > c.h


def test_media_items_and_save(win, tmp_path, small_png, small_pdf):
    img = win.add_media_file(str(small_png))
    assert img.aspect == pytest.approx(0.5)
    assert img.h == pytest.approx(img.w * 0.5)
    pytest.importorskip('pymupdf')
    pdf = win.add_media_file(str(small_pdf))
    assert isinstance(win.doc.layout.get(pdf.id), M.PdfItem)
    assert win.media.qimage(win.doc.layout.get(pdf.id), win.doc.base_dir) is not None
    out = tmp_path / 'sub' / 'layout.json'
    out.parent.mkdir()
    win.doc.save(str(out))
    L = M.Layout.load(out)
    assert L.items[0].path == '../img.png'      # stored relative to the layout file
    import plot_layout as pl
    fl = pl.load_layout(out)
    fl.savefig(tmp_path / 'final.pdf')


def test_render_dialog(win, app):
    win.add_item(M.AxesItem, xlabel='x')
    win.add_item(M.ColorbarItem)
    win.show_render()
    app.processEvents()
    assert not win.render_dialog.label.pixmap().isNull()


def test_preview_uses_matplotlib_font(app):
    """The preview must load the font file matplotlib resolves (regression:
    a bare family string was parsed as a fontconfig pattern and failed)."""
    from matplotlib import font_manager as fm
    from plot_layout.gui.render import resolve_font_family
    from plot_layout.mpl import resolve_font_files
    style = M.Style(font_names='DejaVu Sans')
    path, _ = resolve_font_files(style)
    assert 'DejaVu' in fm.FontProperties(fname=path).get_name()
    assert resolve_font_family(style) == 'DejaVu Sans'


def test_drag_snaps_in_gui(win, app):
    win.set_snap(enabled=True, to_items=True, to_grid=False)
    a = win.add_item(M.AxesItem, x=10, y=10, w=30, h=30)
    b = win.add_item(M.AxesItem, x=60, y=11, w=20, h=20)
    g = win.scene.gfx[b.id]
    vp = win.view.viewport()
    p0 = win.view.mapFromScene(g._hit.center())
    # aim the left edge 0.3 mm right of a's right edge (40 mm); y 0.4 mm above a's bottom
    target = g._hit.center() + QtCore.QPointF(40.3 - 60, -(10.4 - 11))
    drag(vp, p0, win.view.mapFromScene(target))
    app.processEvents()
    moved = win.doc.layout.get(b.id)
    assert (moved.x, moved.y) == pytest.approx((40.0, 10.0))
    assert win.scene.guides == []          # guides cleared after release
    assert '"to_grid": false' in win.settings.value('snap')


def drop_files(widget, paths, pos):
    """Simulate dropping local files on ``widget`` at ``pos`` (widget coordinates)."""
    from plot_layout.gui.qt import QtGui
    mime = QtCore.QMimeData()
    mime.setUrls([QtCore.QUrl.fromLocalFile(str(p)) for p in paths])
    enter = QtGui.QDragEnterEvent(pos, Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    QtWidgets.QApplication.sendEvent(widget, enter)
    assert enter.isAccepted()
    drop = QtGui.QDropEvent(QtCore.QPointF(pos), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    QtWidgets.QApplication.sendEvent(widget, drop)


def test_drop_images_and_pdf_on_preview(win, app, small_png, small_pdf):
    pytest.importorskip('pymupdf')
    # drop point: 20 mm from the left, 40 mm from the bottom
    H = win.doc.layout.height
    pos = win.view.mapFromScene(QtCore.QPointF(20, H - 40))
    drop_files(win.view.viewport(), [small_png, small_pdf], pos)
    app.processEvents()
    items = win.doc.layout.items
    assert [type(i) for i in items] == [M.ImageItem, M.PdfItem]
    img = items[0]
    assert img.x == pytest.approx(20, abs=0.3)
    assert img.y + img.h == pytest.approx(40, abs=0.3)     # top-left corner at the drop point
    assert items[1].x == pytest.approx(img.x + 5)             # later files are offset
    win.doc.undo_stack.undo()                                 # one undo step for the drop
    assert win.doc.layout.items == []


def test_type_detected_from_contents(win, tmp_path, small_pdf):
    pytest.importorskip('pymupdf')
    disguised = tmp_path / 'actually_a_pdf.png'
    disguised.write_bytes(small_pdf.read_bytes())
    item = win.add_media_file(str(disguised))
    assert isinstance(item, M.PdfItem)


def test_drop_unsupported_file_warns(win, tmp_path, monkeypatch):
    warnings = []
    monkeypatch.setattr(QtWidgets.QMessageBox, 'warning', lambda *a, **k: warnings.append(a[2]))
    junk = tmp_path / 'notes.txt'
    junk.write_text('hello')
    win.handle_dropped([str(junk)])
    assert win.doc.layout.items == []
    assert 'notes.txt' in warnings[0]


def test_drop_layout_file_opens_it(win, tmp_path):
    L = M.Layout(width=50, height=40)
    L.add(M.AxesItem(name='dropped'))
    path = tmp_path / 'other.json'
    L.save(path)
    win.handle_dropped([str(path)])
    assert win.doc.path == str(path)
    assert win.doc.layout.items[0].name == 'dropped'


def _png(path, dpi=None, size=(40, 20)):
    import numpy as np
    from PIL import Image
    arr = np.zeros((size[1], size[0], 3), 'uint8')
    Image.fromarray(arr).save(path, **({'dpi': (dpi, dpi)} if dpi else {}))
    return path


def test_insert_at_actual_size(win, tmp_path, small_pdf):
    pytest.importorskip('pymupdf')
    pdf = win.add_media_file(str(small_pdf))               # a 2 x 1 inch figure
    assert (pdf.w, pdf.h) == pytest.approx((50.8, 25.4), abs=0.01)
    assert (pdf.native_w, pdf.native_h) == pytest.approx((50.8, 25.4), abs=0.01)
    img = win.add_media_file(str(_png(tmp_path / 'dpi.png', dpi=100)))
    assert (img.w, img.h) == pytest.approx((40 / 100 * 25.4, 20 / 100 * 25.4), abs=0.01)
    plain = win.add_media_file(str(_png(tmp_path / 'nodpi.png')))
    assert plain.native_w is None and plain.w == pytest.approx(40)   # fallback width
    # the native size survives a save/load round trip
    out = tmp_path / 'layout.json'
    win.doc.save(str(out))
    assert M.Layout.load(out).items[0].native_w == pytest.approx(50.8, abs=0.01)


def test_large_insert_shrinks_and_resets_to_original(win, tmp_path, app):
    W, H = win.doc.layout.width, win.doc.layout.height
    big = win.add_media_file(str(_png(tmp_path / 'big.png', dpi=10, size=(400, 100))))  # 1016 mm wide
    assert big.w == pytest.approx(W) and big.h == pytest.approx(W / 4)
    assert 0 <= big.x and big.x + big.w <= W + 1e-9 and 0 <= big.y and big.y + big.h <= H + 1e-9
    assert 'Scaled down' in win.statusBar().currentMessage()

    # make it smaller, then press "Set to original"
    win.doc.edit('shrink', lambda L: setattr(L.get(big.id), 'w', 20.0) or setattr(L.get(big.id), 'h', 5.0))
    top = win.doc.layout.get(big.id).y + 5.0
    tab = win.tabs.currentWidget()
    assert tab.item_id == big.id
    tab.findChild(QtWidgets.QPushButton, 'set_original_size').click()
    app.processEvents()
    obj = win.doc.layout.get(big.id)
    assert (obj.w, obj.h) == pytest.approx((1016, 254))
    assert obj.y + obj.h == pytest.approx(top)              # top-left corner kept
    win.doc.undo_stack.undo()
    assert win.doc.layout.get(big.id).w == pytest.approx(20)


def test_original_size_unknown_without_dpi(win, tmp_path, app):
    img = win.add_media_file(str(_png(tmp_path / 'nodpi.png')))
    tab = win.tabs.currentWidget()
    assert 'unknown' in form_widget(tab, 'Original size', QtWidgets.QLabel).text()
    n = win.doc.undo_stack.count()
    tab.findChild(QtWidgets.QPushButton, 'set_original_size').click()
    app.processEvents()
    assert win.doc.undo_stack.count() == n                   # nothing changed
    assert win.doc.layout.get(img.id).w == pytest.approx(40)
    assert 'DPI' in win.statusBar().currentMessage()


def test_colorbar_link_and_match(win, app):
    ax = win.add_item(M.AxesItem, name='map', x=10, y=12, w=30, h=27)
    cb = win.add_item(M.ColorbarItem, x=45, y=5, w=3, h=20)
    tab = win.tabs.currentWidget()
    match = tab.findChild(QtWidgets.QPushButton, 'match_source')
    assert not match.isEnabled()
    combo = form_widget(tab, 'Colour scale from', QtWidgets.QComboBox)
    combo.setCurrentIndex(combo.findText('map'))
    app.processEvents()
    assert win.doc.layout.get(cb.id).source == 'map'
    assert match.isEnabled() and 'height of map' in match.text()
    match.click()
    obj = win.doc.layout.get(cb.id)
    assert (obj.y, obj.h, obj.x) == (12, 27, 45)
    # renaming the axes in its tab keeps the link
    win.doc.edit('rename', lambda L: L.rename(ax.id, 'image'))
    assert win.doc.layout.get(cb.id).source == 'image'


def test_export_template(win, tmp_path, monkeypatch):
    win.add_item(M.AxesItem, name='trace')
    win.add_item(M.ColorbarItem, name='cbar', source='trace')
    layout_path = tmp_path / 'fig.json'
    win.doc.save(str(layout_path))
    # through the menu action (regression: triggered(bool) was passed as the path)
    monkeypatch.setattr(QtWidgets.QFileDialog, 'getSaveFileName',
                        lambda *a, **k: (str(tmp_path / 'fig_plot.py'), ''))
    win.a_template.trigger()
    out = tmp_path / 'fig_plot.py'
    text = out.read_text()
    assert "pl.load_layout(HERE / 'fig.json')" in text and "fl.colorbar('cbar')" in text
    # unsaved changes: asks to save first; cancelling writes nothing
    win.add_item(M.AxesItem)
    monkeypatch.setattr(QtWidgets.QMessageBox, 'question',
                        lambda *a, **k: QtWidgets.QMessageBox.Cancel)
    assert win.export_template(str(tmp_path / 'other.py')) is None
    assert not (tmp_path / 'other.py').exists()


def test_copy_template_for_jupyter(win, tmp_path):
    win.add_item(M.AxesItem, name='trace')
    win.doc.save(str(tmp_path / 'fig.json'))
    win.a_copy_template.trigger()
    text = QtWidgets.QApplication.clipboard().text()
    assert f"LAYOUT = Path({str(tmp_path / 'fig.json')!r})" in text
    assert '__file__' not in text and "fl['trace']" in text


def test_arrow_drag_ends_and_body(win, app):
    win.set_snap(enabled=False)
    a = win.add_item(M.ShapeItem, x=20, y=30, dx=30, dy=0)
    assert win.tabs.currentWidget().item_id == a.id
    vp = win.view.viewport()
    H = win.doc.layout.height
    scene = lambda x, y: win.view.mapFromScene(QtCore.QPointF(x, H - y))
    # drag the tip 10 mm up: the start stays
    drag(vp, scene(50, 30), scene(50, 40))
    app.processEvents()
    obj = win.doc.layout.get(a.id)
    assert (obj.x, obj.y) == (20, 30)
    assert (obj.x2, obj.y2) == pytest.approx((50, 40), abs=0.3)
    assert win.doc.undo_stack.undoText() == f'Change {obj.name}'
    # drag the start, holding Shift: the direction snaps to 45°
    from plot_layout.gui.qt import QtGui
    p0, p1 = scene(20, 30), scene(22, 20)
    QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, p0)
    ev = QtGui.QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(p1), Qt.NoButton,
                           Qt.LeftButton, Qt.ShiftModifier)
    QtWidgets.QApplication.sendEvent(vp, ev)
    QTest.mouseRelease(vp, Qt.LeftButton, Qt.ShiftModifier, p1)
    obj = win.doc.layout.get(a.id)
    assert (obj.x2, obj.y2) == pytest.approx((50, 40), abs=0.3)
    assert obj.dx == pytest.approx(obj.dy, abs=0.3)          # 45° exactly
    # drag the middle of the shaft: the whole arrow moves
    x0, y0, dx0, dy0 = obj.x, obj.y, obj.dx, obj.dy
    mid = ((obj.x + obj.x2) / 2, (obj.y + obj.y2) / 2)
    drag(vp, scene(*mid), scene(mid[0] + 5, mid[1] - 5))
    obj = win.doc.layout.get(a.id)
    assert (obj.x, obj.y) == pytest.approx((x0 + 5, y0 - 5), abs=0.3)
    assert (obj.dx, obj.dy) == pytest.approx((dx0, dy0))
    assert win.doc.undo_stack.undoText() == f'Move {obj.name}'


def test_arrow_tab_fields(win, app):
    a = win.add_item(M.ShapeItem, x=20, y=30, dx=30, dy=0)
    tab = win.tabs.currentWidget()
    form_widget(tab, 'Tip y', QtWidgets.QDoubleSpinBox).setValue(40)
    obj = win.doc.layout.get(a.id)
    assert (obj.x, obj.y, obj.x2, obj.y2) == (20, 30, 50, 40)
    form_widget(tab, 'Start x', QtWidgets.QDoubleSpinBox).setValue(10)   # the tip stays
    obj = win.doc.layout.get(a.id)
    assert (obj.x, obj.x2, obj.y2) == (10, 50, 40)
    tab.findChild(QtWidgets.QPushButton, 'reverse_arrow').click()
    obj = win.doc.layout.get(a.id)
    assert (obj.x, obj.y, obj.x2, obj.y2) == (50, 40, 10, 30)
    win.duplicate_item()
    assert len([i for i in win.doc.layout.items if isinstance(i, M.ShapeItem)]) == 2


def test_color_picker_and_validation(win, app, monkeypatch):
    from plot_layout.gui.qt import QtGui
    from plot_layout.gui.fields import ColorEdit
    a = win.add_item(M.ShapeItem)
    tab = win.tabs.currentWidget()
    edit = form_widget(tab, 'Fill colour', ColorEdit)
    monkeypatch.setattr(QtWidgets.QColorDialog, 'getColor',
                        staticmethod(lambda *args, **kw: QtGui.QColor('#123456')))
    edit.button.click()
    assert win.doc.layout.get(a.id).color == '#123456'
    assert edit.edit.text() == '#123456'
    # a cancelled dialog changes nothing
    monkeypatch.setattr(QtWidgets.QColorDialog, 'getColor',
                        staticmethod(lambda *args, **kw: QtGui.QColor()))
    edit.button.click()
    assert win.doc.layout.get(a.id).color == '#123456'
    # typed colours are checked; a bad one is refused and the field reverts
    edit.edit.setText('C1')
    edit.edit.editingFinished.emit()
    assert win.doc.layout.get(a.id).color == 'C1'
    edit.edit.setText('notacolour')
    edit.edit.editingFinished.emit()
    app.processEvents()
    assert win.doc.layout.get(a.id).color == 'C1'
    assert edit.edit.text() == 'C1'
    assert 'not a colour' in win.statusBar().currentMessage()
    # the text tab has the picker too
    win.add_item(M.TextItem)
    form_widget(win.tabs.currentWidget(), 'Colour', ColorEdit)


def test_arrows_and_text_drawn_above_axes(win):
    t = win.add_item(M.TextItem)
    a = win.add_item(M.ShapeItem)
    ax = win.add_item(M.AxesItem)          # listed last, but drawn below
    z = {i: win.scene.gfx[i].zValue() for i in (t.id, a.id, ax.id)}
    assert z[ax.id] < z[a.id] < z[t.id]


def test_preview_rich_text(app):
    from plot_layout.gui import render
    fonts = render.Fonts(M.Style())
    plain = render.PlacedText(fonts, '*(a)* overview', 0, 0, 7)
    rich = render.PlacedText(fonts, '*(a)* overview', 0, 0, 7, rich=True)
    assert [t for _, t, _ in plain.lines[0][2]] == ['*(a)* overview']
    pieces = rich.lines[0][2]
    assert [t for _, t, _ in pieces] == ['(a)', ' overview']
    assert pieces[0][0].italic() and not pieces[1][0].italic()
    assert rich.bbox.width() < plain.bbox.width()        # no stars


def test_shape_type_and_outline_only(win, app):
    s = win.add_item(M.ShapeItem, kind='arrow', x=20, y=30, dx=30, dy=0)
    tab = win.tabs.currentWidget()
    head = form_widget(tab, 'Head width', QtWidgets.QDoubleSpinBox)
    assert head.isVisibleTo(tab)
    combo = form_widget(tab, 'Type', QtWidgets.QComboBox)
    combo.setCurrentIndex(combo.findText('star'))
    app.processEvents()
    obj = win.doc.layout.get(s.id)
    assert obj.kind == 'star' and obj.get_points() == [(20, 30), (50, 30)]   # points kept
    assert not head.isVisibleTo(tab)
    assert form_widget(tab, 'Points', QtWidgets.QSpinBox).isVisibleTo(tab)
    form_widget(tab, 'Diameter to x', QtWidgets.QDoubleSpinBox)       # labels follow the type
    fill = form_widget(tab, 'Fill', QtWidgets.QCheckBox)
    fill.setChecked(False)
    obj = win.doc.layout.get(s.id)
    assert not obj.fill and obj.edge_width > 0 and obj.edge_color == obj.color
    win.add_item(M.ShapeItem, kind='box')
    assert win.doc.layout.items[-1].name == 'box1'
    win.shape_menu.actions()[2].trigger()                               # Add Circle
    assert win.doc.layout.items[-1].kind == 'circle'


def test_lines_tab_and_drag(win, app):
    win.set_snap(enabled=False)
    item = win.a_add_lines.trigger() or win.doc.layout.items[-1]
    assert isinstance(item, M.LineItem) and len(item.segments) == 1
    tab = win.tabs.currentWidget()
    tab.findChild(QtWidgets.QPushButton, 'add_line').click()
    tab.findChild(QtWidgets.QPushButton, 'add_line').click()
    assert len(win.doc.layout.get(item.id).segments) == 3
    table = tab.findChild(QtWidgets.QTableWidget, 'segments')
    assert table.rowCount() == 3
    table.item(0, 0).setText('5')
    seg0 = win.doc.layout.get(item.id).segments[0]
    assert seg0[0] == 5
    table.item(0, 1).setText('nonsense')                     # refused, reverted
    assert table.item(0, 1).text() == f'{seg0[1]:.4g}'
    table.selectRow(1)
    tab.findChild(QtWidgets.QPushButton, 'remove_line').click()
    segs = win.doc.layout.get(item.id).segments
    assert len(segs) == 2 and segs[0] == seg0
    # drag the end of the second line in the preview
    H = win.doc.layout.height
    scene = lambda x, y: win.view.mapFromScene(QtCore.QPointF(x, H - y))
    x2, y2 = segs[1][2], segs[1][3]
    drag(win.view.viewport(), scene(x2, y2), scene(x2 + 4, y2 + 6))
    new = win.doc.layout.get(item.id).segments
    assert new[0] == seg0
    assert new[1][2:] == pytest.approx([x2 + 4, y2 + 6], abs=0.3)
    assert win.doc.undo_stack.undoText() == f'Change {item.name}'
    # arrow keys move all lines
    win.view.setFocus()
    QTest.keyClick(win.view, Qt.Key_Right)
    assert win.doc.layout.get(item.id).segments[0][0] == pytest.approx(5.1)


def test_usetex_option_and_preview(win):
    from plot_layout.gui import render
    box = form_widget(win.figure_tab, 'Use LaTeX', QtWidgets.QCheckBox)
    box.setChecked(True)
    assert win.doc.layout.style.usetex
    fonts = win.scene._fonts
    assert fonts.usetex and fonts.ticks is not fonts      # tick labels are math: CM
    assert render.simplify_tex(r'50\% \textbf{b} \& $\vec{v}$') == r'50% b & $\vec{v}$'
    assert render.simplify_math(r'$\vec{v}$') == 'v⃗'
    assert render.simplify_math(r'$\vec{\omega} + \vec\omega$') == 'ω⃗ + ω⃗'
    assert render.simplify_math(r'$\hat{n}\cdot\vec{v}$') == 'n̂·v⃗'


def _pdf_bytes(small_pdf):
    return open(small_pdf, 'rb').read()


def test_drop_pdf_data_from_another_app(win, app, small_pdf):
    """LaTeXiT and the like drag the PDF itself, not a file."""
    pytest.importorskip('pymupdf')
    from plot_layout.gui.qt import QtGui
    mime = QtCore.QMimeData()
    mime.setData('application/pdf', _pdf_bytes(small_pdf))
    mime.setImageData(QtGui.QImage(10, 10, QtGui.QImage.Format_RGB32))   # raster fallback: not used
    H = win.doc.layout.height
    pos = win.view.mapFromScene(QtCore.QPointF(20, H - 40))
    widget = win.view.viewport()
    enter = QtGui.QDragEnterEvent(pos, Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    QtWidgets.QApplication.sendEvent(widget, enter)
    assert enter.isAccepted()
    drop = QtGui.QDropEvent(QtCore.QPointF(pos), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    QtWidgets.QApplication.sendEvent(widget, drop)
    app.processEvents()
    (item,) = win.doc.layout.items
    assert isinstance(item, M.PdfItem)
    assert item.path == '' and item.embed and item.data      # embedded, no temporary path
    assert item.w == pytest.approx(2 * 25.4) and item.native_w == pytest.approx(2 * 25.4)
    assert item.x == pytest.approx(20, abs=0.3)


def test_paste_pdf_or_image(win, app, small_pdf):
    pytest.importorskip('pymupdf')
    from plot_layout.gui.qt import QtGui
    cb = QtWidgets.QApplication.clipboard()
    mime = QtCore.QMimeData()
    mime.setData('application/pdf', _pdf_bytes(small_pdf))
    cb.setMimeData(mime)
    win.a_paste.trigger()
    img = QtGui.QImage(30, 20, QtGui.QImage.Format_RGB32)
    img.fill(QtGui.QColor('red'))
    img.setDotsPerMeterX(round(300 / 0.0254))
    img.setDotsPerMeterY(round(300 / 0.0254))
    cb.setImage(img)
    win.a_paste.trigger()
    a, b = win.doc.layout.items
    assert isinstance(a, M.PdfItem) and type(b) is M.ImageItem and b.path == ''
    assert b.w == pytest.approx(30 / 300 * 25.4, rel=0.02)       # the image's DPI gives its size
    cb.setText('just text')
    win.a_paste.trigger()
    assert len(win.doc.layout.items) == 2
    assert 'Nothing to paste' in win.statusBar().currentMessage()


def test_equation_dialog(win):
    from plot_layout.gui.main_window import EquationDialog
    win.doc.edit('size', lambda layout: setattr(layout.style, 'font_size', 8))
    d = EquationDialog(win)
    assert d.latexit_size == 8
    assert '[helvet]{sfmath}' in d.latexit_edit.toPlainText()
    assert r'\fontsize{8bp}' in d.tex_edit.toPlainText()
    d._copy(d.tex_edit)
    assert QtWidgets.QApplication.clipboard().text().startswith('% Equation')


@pytest.mark.skipif(sys.platform != 'darwin', reason='macOS pasteboards')
def test_mac_pasteboard_pdf(small_pdf):
    """LaTeXiT's PDF is on the macOS pasteboard, where Qt 5 can't see it."""
    import ctypes
    import uuid
    from plot_layout.gui import macpasteboard as mp
    rt = mp._runtime()
    name = f'plot_layout.test.{uuid.uuid4()}'      # a private pasteboard, not the user's
    pb = rt.pasteboard(name)
    data = _pdf_bytes(small_pdf)
    nsdata = rt.send(rt.cls('NSData'), 'dataWithBytes:length:', data, len(data),
                     argtypes=(ctypes.c_char_p, ctypes.c_ulong))
    try:
        rt.send(pb, 'clearContents', restype=ctypes.c_long)
        assert rt.send(pb, 'setData:forType:', nsdata, rt.nsstring('com.adobe.pdf'),
                       restype=ctypes.c_bool, argtypes=(ctypes.c_void_p, ctypes.c_void_p))
        assert mp.has_pdf(name) and mp.pdf_data(name) == data
        assert not mp.active()          # offscreen tests never read the real pasteboards
    finally:
        rt.send(pb, 'releaseGlobally', restype=None)
