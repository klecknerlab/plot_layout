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
