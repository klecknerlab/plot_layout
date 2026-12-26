"""Main window: preview on the left, settings tabs on the right."""

import io
import json
import os

from .qt import QtCore, QtGui, QtWidgets, Qt
from .document import Document
from .canvas import PreviewScene, PreviewView
from .media import (MediaCache, read_media_file, detect_kind, MEDIA_FILTER,
                    mime_has_media, mime_media_files, is_pasted_file, describe_formats)
from . import macpasteboard
from .snap import SnapSettings
from . import tabs
from .. import model as M
from ..presets import load_presets
from ..units import DISPLAY_UNITS, from_mm, to_mm
from ..template import make_template, default_script_path

FILE_FILTER = 'Plot layouts (*.json);;All files (*)'


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, path=None):
        super().__init__()
        self.doc = Document(self)
        self.media = MediaCache()
        self.presets = load_presets()
        self.scene = PreviewScene(self.doc, self.media, self)
        self.view = PreviewView(self.scene)
        self.render_dialog = None
        self.settings = app_settings()
        self.scene.snap = load_snap_settings(self.settings)

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setMovable(True)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setDocumentMode(True)
        self.figure_tab = tabs.figure_tab(self.doc, self.presets)
        self.tabs.addTab(self.figure_tab, 'Figure')
        self.item_tabs = {}        # id -> tab widget
        self._moving_tabs = False  # guard while tabs are moved programmatically

        splitter = QtWidgets.QSplitter()
        splitter.addWidget(self.view)
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([800, 380])
        self.setCentralWidget(splitter)

        self.coord_label = QtWidgets.QLabel()
        self.statusBar().addPermanentWidget(self.coord_label)
        self.zoom_label = QtWidgets.QLabel()
        self.statusBar().addPermanentWidget(self.zoom_label)

        self._make_actions()
        self._make_menus_and_toolbar()

        self.doc.changed.connect(self.on_doc_changed)
        self.doc.message.connect(lambda m: self.statusBar().showMessage(m, 6000))
        self.doc.undo_stack.cleanChanged.connect(lambda _c: self._update_title())
        self.scene.selection_changed.connect(self.on_scene_selection)
        self.scene.status.connect(lambda m: self.statusBar().showMessage(m, 4000))
        self.view.mouse_moved.connect(self.on_mouse_moved)
        self.view.files_dropped.connect(self.handle_dropped)
        self.setAcceptDrops(True)
        self.view.zoom_changed.connect(lambda s: self.zoom_label.setText(f'{s:.1f} px/mm'))
        self.tabs.currentChanged.connect(self.on_tab_changed)
        self.tabs.tabBar().tabMoved.connect(self.on_tab_moved)

        self.resize(1250, 800)
        if path:
            self.open_path(path)
        else:
            self.on_doc_changed()
        QtCore.QTimer.singleShot(0, self.view.fit)

    # -- actions ----------------------------------------------------------------
    def _action(self, text, slot, shortcut=None, tip=None):
        a = QtWidgets.QAction(text, self)
        # triggered(bool) passes `checked`: give it only to checkable (toggle)
        # actions, so plain slots with optional arguments are not called with False.
        a.triggered.connect(lambda checked=False: slot(checked) if a.isCheckable() else slot())
        if shortcut:
            a.setShortcut(QtGui.QKeySequence(shortcut))
        if tip:
            a.setToolTip(tip)
            a.setStatusTip(tip)
        return a

    def _make_actions(self):
        A = self._action
        K = QtGui.QKeySequence
        self.a_new = A('&New', self.new_file, K.New)
        self.a_open = A('&Open…', self.open_file, K.Open)
        self.a_save = A('&Save', self.save_file, K.Save)
        self.a_save_as = A('Save &As…', self.save_file_as, K.SaveAs)
        self.a_export = A('&Export skeleton…', self.export_skeleton,
                          tip='Render the layout with empty axes through matplotlib (PDF, PNG, SVG)')
        self.a_template = A('Export &Python template…', self.export_template,
                            tip='Write a starter plotting script, with commented examples for every item')
        self.a_copy_template = A('&Copy Python template (Jupyter)', self.copy_template, 'Ctrl+Shift+C',
                                 'Copy the starter code to the clipboard, ready to paste into a '
                                 'notebook cell (uses the layout\'s absolute path)')
        self.a_quit = A('&Quit', self.close, K.Quit)
        self.a_undo = self.doc.undo_stack.createUndoAction(self, '&Undo')
        self.a_undo.setShortcut(K.Undo)
        self.a_redo = self.doc.undo_stack.createRedoAction(self, '&Redo')
        self.a_redo.setShortcut(K.Redo)
        # Short toolbar versions (the menu actions' text includes the command name).
        stack = self.doc.undo_stack
        self.a_undo_tb = A('Undo', stack.undo)
        self.a_redo_tb = A('Redo', stack.redo)
        for act, signal, ok, tip in ((self.a_undo_tb, stack.canUndoChanged, stack.canUndo, stack.undoText),
                                     (self.a_redo_tb, stack.canRedoChanged, stack.canRedo, stack.redoText)):
            signal.connect(act.setEnabled)
            act.setEnabled(ok())
        stack.indexChanged.connect(self._update_undo_tips)
        self.a_add_axes = A('Add &Axes', lambda: self.add_item(M.AxesItem), 'Ctrl+1',
                            'Add a plot axes')
        self.a_add_cbar = A('Add &Colorbar', lambda: self.add_item(M.ColorbarItem), 'Ctrl+2',
                            'Add a colorbar axes, positioned independently')
        self.a_add_text = A('Add &Text', lambda: self.add_item(M.TextItem), 'Ctrl+3',
                            'Add a free text label')
        self.a_add_image = A('Add &Image…', self.add_media, 'Ctrl+4',
                             'Insert raster images or PDFs (PDFs stay vector on PDF export); '
                             'you can also drag files onto the preview')
        self.a_add_arrow = A('Add A&rrow', lambda: self.add_item(M.ShapeItem, kind='arrow'),
                             'Ctrl+5', 'Add a block arrow; drag its ends in the preview')
        self.a_add_box = A('Add &Box', lambda: self.add_item(M.ShapeItem, kind='box'),
                           tip='Add a rectangle; drag its corners in the preview')
        self.a_add_circle = A('Add C&ircle', lambda: self.add_item(M.ShapeItem, kind='circle'),
                              tip='Add a circle; drag the ends of a diameter in the preview')
        self.a_add_star = A('Add &Star', lambda: self.add_item(M.ShapeItem, kind='star'),
                            tip='Add a star; drag the ends of a diameter in the preview')
        self.a_add_lines = A('Add &Lines', lambda: self.add_item(M.LineItem), 'Ctrl+6',
                             'Add straight lines (one item can hold several, with the same '
                             'colour and width)')
        self.a_duplicate = A('&Duplicate', self.duplicate_item, 'Ctrl+D')
        self.a_paste = A('&Paste image or PDF', self.paste, K.Paste,
                         tip='Insert an image or PDF from the clipboard, e.g. an equation copied in LaTeXiT')
        self.a_delete = A('De&lete', self.delete_item, tip='Delete the selected item (Del in the preview)')
        self.a_fit = A('&Fit to window', self.view.fit, 'Ctrl+0')
        self.a_zoom_in = A('Zoom &in', lambda: self.view.zoom(1.25), K.ZoomIn)
        self.a_zoom_out = A('Zoom &out', lambda: self.view.zoom(0.8), K.ZoomOut)
        self.a_actual = A('&Actual size', self.view.set_actual_size, 'Ctrl+9')
        self.a_extents = A('Show label &extents', self.toggle_extents)
        self.a_extents.setCheckable(True)
        self.a_extents.setChecked(True)
        self.a_render = A('&Render with matplotlib', self.show_render, 'Ctrl+R',
                          'Show an exact rendering of the layout through matplotlib')
        self.a_usage = A('&Using the layout in Python…', self.show_usage)
        self.a_equations = A('&LaTeX for equations…', self.show_equations,
                             tip='LaTeX preamble and font size that match the figure, for '
                                 'equations made in LaTeXiT or pdflatex and inserted as PDFs')

        # Snapping (editor preferences, not part of the layout file).
        snap = self.scene.snap
        self.a_snap = A('&Snap', lambda on: self.set_snap(enabled=on), tip=(
            'Snap to other items, the page and the grid while dragging '
            '(hold Alt/Option to suspend)'))
        self.a_snap_items = A('Snap to &items and page', lambda on: self.set_snap(to_items=on),
                              tip='Edges and centres of other items and of the page; '
                                  'also matching widths/heights when resizing')
        self.a_snap_grid = A('Snap to &grid', lambda on: self.set_snap(to_grid=on))
        self.a_show_grid = A('Show g&rid', lambda on: self.set_snap(show_grid=on))
        for a, v in ((self.a_snap, snap.enabled), (self.a_snap_items, snap.to_items),
                     (self.a_snap_grid, snap.to_grid), (self.a_show_grid, snap.show_grid)):
            a.setCheckable(True)
            a.setChecked(v)
        self.a_grid_spacing = A('Grid &spacing…', self.ask_grid_spacing)

    def _make_menus_and_toolbar(self):
        mb = self.menuBar()
        m = mb.addMenu('&File')
        for a in (self.a_new, self.a_open, self.a_save, self.a_save_as, None, self.a_export,
                  self.a_template, self.a_copy_template, None, self.a_quit):
            m.addSeparator() if a is None else m.addAction(a)
        m = mb.addMenu('&Edit')
        for a in (self.a_undo, self.a_redo, None, self.a_paste, self.a_duplicate, self.a_delete):
            m.addSeparator() if a is None else m.addAction(a)
        m = mb.addMenu('&Insert')
        for a in (self.a_add_axes, self.a_add_cbar, self.a_add_text, self.a_add_image, None,
                  self.a_add_arrow, self.a_add_box, self.a_add_circle, self.a_add_star,
                  self.a_add_lines):
            m.addSeparator() if a is None else m.addAction(a)
        self.shape_menu = QtWidgets.QMenu('Shapes', self)
        for a in (self.a_add_arrow, self.a_add_box, self.a_add_circle, self.a_add_star):
            self.shape_menu.addAction(a)
        m = mb.addMenu('&View')
        for a in (self.a_fit, self.a_zoom_in, self.a_zoom_out, self.a_actual, None,
                  self.a_extents, None, self.a_render):
            m.addSeparator() if a is None else m.addAction(a)
        m.addSeparator()
        self.snap_menu = m.addMenu('S&napping')
        for a in (self.a_snap, None, self.a_snap_items, self.a_snap_grid, self.a_show_grid,
                  self.a_grid_spacing):
            self.snap_menu.addSeparator() if a is None else self.snap_menu.addAction(a)
        m = mb.addMenu('&Help')
        m.addAction(self.a_usage)
        m.addAction(self.a_equations)

        tb = self.addToolBar('Main')
        tb.setObjectName('main_toolbar')
        tb.setToolButtonStyle(Qt.ToolButtonTextOnly)
        tb.setMovable(False)
        for a in (self.a_new, self.a_open, self.a_save, None, self.a_undo_tb, self.a_redo_tb, None,
                  self.a_add_axes, self.a_add_cbar, self.a_add_text, self.a_add_image,
                  'shapes', self.a_add_lines, None, self.a_duplicate, self.a_delete, None,
                  self.a_fit, self.a_render):
            if a == 'shapes':
                # One button for the shapes: click for an arrow, or pick from its menu.
                b = QtWidgets.QToolButton()
                b.setDefaultAction(self.a_add_arrow)
                b.setMenu(self.shape_menu)
                b.setPopupMode(QtWidgets.QToolButton.MenuButtonPopup)
                b.setToolButtonStyle(Qt.ToolButtonTextOnly)
                tb.addWidget(b)
            else:
                tb.addSeparator() if a is None else tb.addAction(a)
        tb.addSeparator()
        snap_button = QtWidgets.QToolButton()
        snap_button.setDefaultAction(self.a_snap)
        snap_button.setMenu(self.snap_menu)
        snap_button.setPopupMode(QtWidgets.QToolButton.MenuButtonPopup)
        snap_button.setToolButtonStyle(Qt.ToolButtonTextOnly)
        tb.addWidget(snap_button)
        tb.addSeparator()
        tb.addWidget(QtWidgets.QLabel(' Units: '))
        self.unit_combo = QtWidgets.QComboBox()
        self.unit_combo.addItems(DISPLAY_UNITS)
        self.unit_combo.currentTextChanged.connect(self.set_unit)
        tb.addWidget(self.unit_combo)

    # -- document sync -----------------------------------------------------------
    def on_doc_changed(self):
        layout = self.doc.layout
        self._sync_tabs()
        self.scene.sync()
        self.figure_tab.form.refresh()
        for iid, tab in self.item_tabs.items():
            tab.form.refresh()
        blocked = self.unit_combo.blockSignals(True)
        self.unit_combo.setCurrentText(layout.display_unit)
        self.unit_combo.blockSignals(blocked)
        self._update_title()
        self._update_snap_text()
        if self.view.auto_fit:
            self.view.fit()
        if self.render_dialog is not None and self.render_dialog.isVisible() \
                and self.render_dialog.auto.isChecked():
            self.render_dialog.schedule()

    def _sync_tabs(self):
        layout = self.doc.layout
        ids = [item.id for item in layout.items]
        current_ids = [self.tabs.widget(i).item_id for i in range(1, self.tabs.count())]
        if ids != current_ids:
            selected = self.scene.selected
            blocked = self.tabs.blockSignals(True)
            # Remove tabs of deleted items, create new ones, then order like the model.
            for iid in list(self.item_tabs):
                if iid not in ids:
                    tab = self.item_tabs.pop(iid)
                    self.tabs.removeTab(self.tabs.indexOf(tab))
                    tab.deleteLater()
            for item in layout.items:
                if item.id not in self.item_tabs:
                    tab = tabs.item_tab(self.doc, item)
                    tab.item_id = item.id
                    self.item_tabs[item.id] = tab
                    self.tabs.addTab(tab, item.name)
            bar = self.tabs.tabBar()
            self._moving_tabs = True
            try:
                for target, iid in enumerate(ids, start=1):
                    cur = self.tabs.indexOf(self.item_tabs[iid])
                    if cur != target:
                        bar.moveTab(cur, target)
            finally:
                self._moving_tabs = False
            self.tabs.blockSignals(blocked)
            if selected in self.item_tabs:
                self.tabs.setCurrentWidget(self.item_tabs[selected])
            elif selected is None:
                self.tabs.setCurrentIndex(0)
        for item in layout.items:
            i = self.tabs.indexOf(self.item_tabs[item.id])
            if self.tabs.tabText(i) != item.name:
                self.tabs.setTabText(i, item.name)
            self.tabs.setTabToolTip(i, f'{item.TYPE}: {item.name}')

    def _update_undo_tips(self, _index=None):
        try:
            stack = self.doc.undo_stack
            self.a_undo_tb.setToolTip(f'Undo {stack.undoText()}')
            self.a_redo_tb.setToolTip(f'Redo {stack.redoText()}')
        except RuntimeError:   # undo stack already destroyed (window closing)
            pass

    def _update_title(self):
        name = os.path.basename(self.doc.path) if self.doc.path else 'untitled'
        try:
            dirty = '' if self.doc.undo_stack.isClean() else ' *'
        except RuntimeError:   # undo stack already destroyed (window closing)
            return
        self.setWindowTitle(f'{name}{dirty} — plot_layout')

    # -- selection ------------------------------------------------------------------
    def on_scene_selection(self, item_id):
        tab = self.item_tabs.get(item_id) if item_id else self.figure_tab
        if tab is not None and self.tabs.currentWidget() is not tab:
            blocked = self.tabs.blockSignals(True)
            self.tabs.setCurrentWidget(tab)
            self.tabs.blockSignals(blocked)

    def on_tab_changed(self, index):
        w = self.tabs.widget(index)
        self.scene.select(getattr(w, 'item_id', None), emit=False)

    def on_tab_moved(self, _from, _to):
        # Note: never block the tab bar's signals here; QTabWidget relies on
        # tabMoved to keep its pages in step with the tabs.
        if self._moving_tabs:
            return
        fig_index = self.tabs.indexOf(self.figure_tab)
        if fig_index != 0:   # keep the figure tab first
            self._moving_tabs = True
            try:
                self.tabs.tabBar().moveTab(fig_index, 0)
            finally:
                self._moving_tabs = False
        order = [self.tabs.widget(i).item_id for i in range(1, self.tabs.count())]

        def fn(layout):
            by_id = {item.id: item for item in layout.items}
            layout.items = [by_id[i] for i in order if i in by_id]
        self.doc.edit('Reorder items', fn)

    def on_mouse_moved(self, x, y):
        unit = self.doc.layout.display_unit
        self.coord_label.setText(f'x={from_mm(x, unit):.3g}  y={from_mm(y, unit):.3g} {unit}')

    # -- editing ------------------------------------------------------------------------
    def set_unit(self, unit):
        if unit and unit != self.doc.layout.display_unit:
            self.doc.edit('Change units', lambda layout: setattr(layout, 'display_unit', unit))

    def _place_new(self, item, layout, given=()):
        """Default position (and size) for a new item; keys in ``given`` are kept.

        New items are offset a little so they do not sit exactly on top of each other.
        """
        W, H = layout.width, layout.height
        if item.HAS_POINTS:
            off = 5.0 * (sum(1 for it in layout.items if it.HAS_POINTS) % 6)
        if isinstance(item, M.ShapeItem):
            if not ({'dx', 'dy'} & set(given)):
                s = min(12.0, 0.2 * W, 0.2 * H)
                item.dx, item.dy = {'arrow': (min(20.0, 0.3 * W), -min(10.0, 0.2 * H)),
                                    'box': (1.5 * s, -s)}.get(item.kind, (0.0, s))
            if 'x' not in given:
                item.x = 0.35 * W + off
            if 'y' not in given:
                item.y = (0.4 if item.kind in ('circle', 'star') else 0.6) * H - off
            return
        if isinstance(item, M.LineItem):
            if 'segments' not in given:
                x, y, L = 0.3 * W + off, 0.5 * H - off, min(20.0, 0.3 * W)
                item.segments = [[x, y, x + L, y]]
            return
        if not item.HAS_BOX:
            if 'x' not in given:
                item.x = 0.1 * layout.width
            if 'y' not in given:
                item.y = 0.9 * layout.height
            return
        if not ({'w', 'h'} & set(given)):
            if isinstance(item, M.ColorbarItem):
                item.h = min(item.h, 0.6 * layout.height)
            else:
                item.w = min(item.w, 0.45 * layout.width)
                item.h = min(item.h, 0.6 * layout.height)
        n = sum(1 for it in layout.items if type(it) is type(item))
        off = 5.0 * (n % 6)
        if 'x' not in given:
            if isinstance(item, M.ColorbarItem):
                item.x = min(layout.width - 10, 0.8 * layout.width) - off
            else:
                item.x = 15.0 + off
        if 'y' not in given:
            item.y = max(1.0, min(10.0 + off, layout.height - item.h - 1))

    def add_item(self, cls, **kw):
        item = cls(**kw)
        self._place_new(item, self.doc.layout, given=kw)

        def fn(layout):
            layout.add(item)
        self.doc.edit(f'Add {cls.TYPE}', fn)
        self.select(item.id)
        return item

    def add_media(self):
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self, 'Insert images or PDFs', self.doc.base_dir, MEDIA_FILTER)
        if paths:
            self.add_media_files(paths)

    def add_media_file(self, path):
        """Insert one image or PDF; returns the new item or None."""
        new = self.add_media_files([path])
        return new[0] if new else None

    def add_media_files(self, paths, at=None):
        """Insert images/PDFs (type detected from the contents) as one undo step.

        ``at`` is an optional ``(x, y)`` in model mm for the top-left corner of
        the first item (e.g. a drop position); further items are offset.
        """
        layout = self.doc.layout
        new, errors, scaled = [], [], []
        for path in paths:
            name = os.path.basename(path)
            kind = detect_kind(path)
            if kind is None:
                errors.append(f'{name}: not an image or PDF')
                continue
            try:
                info = read_media_file(path, kind == 'pdf')
            except Exception as e:
                errors.append(f'{name}: {e}')
                continue
            cls = M.PdfItem if kind == 'pdf' else M.ImageItem
            native = info['native']
            if native:
                # Actual size (PDF page box, or pixels / DPI), shrunk to fit the page.
                w, h = native
                fit = min(1.0, layout.width / w, layout.height / h)
                if fit < 1.0:
                    w, h = w * fit, h * fit
                    scaled.append(f'{name} ({fit:.0%})')
            else:
                # An image without DPI information has no physical size.
                w = min(40.0, 0.45 * layout.width)
                h = w * info['aspect']
            item = cls(path='' if is_pasted_file(path) else os.path.abspath(path),
                       data=info['data'], data_format=info['data_format'],
                       aspect=info['aspect'], w=w, h=h,
                       native_w=native[0] if native else None, native_h=native[1] if native else None)
            off = 5.0 * len(new)
            if at is not None:
                item.x, item.y = at[0] + off, at[1] - h - off
            else:
                self._place_new(item, layout, given=('w', 'h'))
                item.x += off
                item.y -= off
                # Keep large items on the page.
                item.x = max(0.0, min(item.x, layout.width - w))
                item.y = max(0.0, min(item.y, layout.height - h))
            new.append(item)
        if new:
            text = (f'Insert {os.path.basename(new[0].path) or new[0].TYPE}' if len(new) == 1
                    else f'Insert {len(new)} files')

            def fn(layout):
                for item in new:
                    layout.add(item)
            self.doc.edit(text, fn)
            self.select(new[-1].id)
            if scaled:
                self.statusBar().showMessage('Scaled down to fit the page: ' + ', '.join(scaled), 8000)
        if errors:
            QtWidgets.QMessageBox.warning(self, 'Insert', 'Could not insert:\n' + '\n'.join(errors))
        return new

    # -- drag and drop, paste ----------------------------------------------------
    @staticmethod
    def dropped_files(mime):
        return mime_media_files(mime, macpasteboard.DRAG)

    def paste(self):
        """Insert an image or PDF from the clipboard (e.g. copied in LaTeXiT)."""
        md = QtWidgets.QApplication.clipboard().mimeData()
        paths = mime_media_files(md, macpasteboard.GENERAL) if md is not None else []
        if paths:
            self.handle_dropped(paths)
        else:
            formats = describe_formats(md, macpasteboard.GENERAL)
            self.statusBar().showMessage('Nothing to paste: the clipboard has no image or PDF'
                                         + (f' ({formats})' if formats else ''), 8000)

    def handle_dropped(self, paths, at=None):
        layouts = [p for p in paths if p.lower().endswith('.json')]
        media = [p for p in paths if not p.lower().endswith('.json')]
        if layouts and not media:
            if self.maybe_save():
                self.open_path(layouts[0])
            return
        if media:
            self.add_media_files(media, at)

    def dragEnterEvent(self, event):
        if mime_has_media(event.mimeData(), macpasteboard.DRAG):
            event.acceptProposedAction()

    def dropEvent(self, event):
        # Drops outside the preview (e.g. on the tabs) use the default placement.
        paths = self.dropped_files(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self.handle_dropped(paths)

    def selected_item(self):
        return self.doc.layout.get(self.scene.selected) if self.scene.selected else None

    def select(self, item_id):
        self.scene.select(item_id)

    def duplicate_item(self):
        item = self.selected_item()
        if item is None:
            return
        d = M.Layout(items=[item]).to_dict()['items'][0]
        d.pop('type')
        d.pop('id')
        new = type(item)(**d)
        new.name = ''
        new.translate(5.0, 0.0 if isinstance(item, M.TextItem) else -5.0)
        self.doc.edit(f'Duplicate {item.name}', lambda layout: layout.add(new))
        self.select(new.id)

    def delete_item(self):
        item = self.selected_item()
        if item is not None:
            iid = item.id
            self.doc.edit(f'Delete {item.name}', lambda layout: layout.remove(iid))

    def set_snap(self, **kw):
        for k, v in kw.items():
            setattr(self.scene.snap, k, v)
        self.settings.setValue('snap', json.dumps(self.scene.snap.to_dict()))
        self.scene.update()
        self._update_snap_text()

    def _update_snap_text(self):
        unit = self.doc.layout.display_unit
        self.a_grid_spacing.setText(
            f'Grid spacing ({from_mm(self.scene.snap.grid_mm, unit):g} {unit})…')

    def ask_grid_spacing(self):
        unit = self.doc.layout.display_unit
        decimals = {'mm': 2, 'cm': 3, 'in': 4, 'pt': 1}.get(unit, 3)
        v, ok = QtWidgets.QInputDialog.getDouble(
            self, 'Grid spacing', f'Grid spacing ({unit}):',
            from_mm(self.scene.snap.grid_mm, unit), 10 ** -decimals, 1000.0, decimals)
        if ok and v > 0:
            self.set_snap(grid_mm=to_mm(v, unit))

    def toggle_extents(self, on):
        self.scene.show_extents = on
        self.scene.update()

    # -- files ----------------------------------------------------------------------------
    def maybe_save(self):
        if self.doc.undo_stack.isClean():
            return True
        r = QtWidgets.QMessageBox.question(
            self, 'Unsaved changes', 'Save changes to the current layout?',
            QtWidgets.QMessageBox.Save | QtWidgets.QMessageBox.Discard | QtWidgets.QMessageBox.Cancel)
        if r == QtWidgets.QMessageBox.Save:
            return self.save_file()
        return r == QtWidgets.QMessageBox.Discard

    def new_file(self):
        if self.maybe_save():
            self.doc.new()
            self.view.fit()

    def open_file(self):
        if not self.maybe_save():
            return
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, 'Open layout', self.doc.base_dir, FILE_FILTER)
        if path:
            self.open_path(path)

    def open_path(self, path):
        try:
            self.doc.open(path)
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, 'Open', f'Could not open {path}:\n{e}')
            self.on_doc_changed()
            return
        self.view.fit()

    def save_file(self):
        if self.doc.path is None:
            return self.save_file_as()
        return self._save(self.doc.path)

    def save_file_as(self):
        start = self.doc.path or os.path.join(self.doc.base_dir, 'figure.json')
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, 'Save layout', start, FILE_FILTER)
        if not path:
            return False
        if not os.path.splitext(path)[1]:
            path += '.json'
        return self._save(path)

    def _save(self, path):
        try:
            self.doc.save(path)
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, 'Save', f'Could not save {path}:\n{e}')
            return False
        self.statusBar().showMessage(f'Saved {path}', 4000)
        return True

    def export_skeleton(self):
        start = os.path.splitext(self.doc.path or os.path.join(self.doc.base_dir, 'figure'))[0] + '_skeleton.pdf'
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, 'Export skeleton', start, 'PDF (*.pdf);;PNG (*.png);;SVG (*.svg);;All files (*)')
        if not path:
            return
        try:
            from ..mpl import render_skeleton
            render_skeleton(self.doc.layout.copy(), path, base_dir=self.doc.base_dir)
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, 'Export', f'Export failed:\n{e}')
            return
        self.statusBar().showMessage(f'Exported {path}', 4000)

    def export_template(self, path=None):
        """Write a starter plotting script.  The layout must be saved first."""
        if self.doc.path is None or not self.doc.undo_stack.isClean():
            answer = QtWidgets.QMessageBox.question(
                self, 'Export Python template',
                'The script loads the layout file, so the layout is saved first.',
                QtWidgets.QMessageBox.Save | QtWidgets.QMessageBox.Cancel, QtWidgets.QMessageBox.Save)
            if answer != QtWidgets.QMessageBox.Save or not self.save_file():
                return None
        if path is None:
            path, _ = QtWidgets.QFileDialog.getSaveFileName(
                self, 'Export Python template', default_script_path(self.doc.path),
                'Python (*.py);;All files (*)')
            if not path:
                return None
        try:
            with open(path, 'w') as f:
                f.write(make_template(self.doc.layout, self.doc.path, path))
        except OSError as e:
            QtWidgets.QMessageBox.critical(self, 'Export', f'Could not write {path}:\n{e}')
            return None
        self.statusBar().showMessage(f'Wrote {path}', 4000)
        return path

    def copy_template(self):
        """Copy the notebook version of the template to the clipboard."""
        text = make_template(self.doc.layout, self.doc.path, notebook=True)
        QtWidgets.QApplication.clipboard().setText(text)
        if self.doc.path is None:
            msg = 'Copied the Python template. Save the layout and fix the path in LAYOUT.'
        elif not self.doc.undo_stack.isClean():
            msg = 'Copied the Python template. Save the layout so the notebook sees your changes.'
        else:
            msg = 'Copied the Python template; paste it into a notebook cell.'
        self.statusBar().showMessage(msg, 8000)
        return text

    def closeEvent(self, event):
        if self.maybe_save():
            event.accept()
        else:
            event.ignore()

    # -- dialogs --------------------------------------------------------------------------
    def show_render(self):
        if self.render_dialog is None:
            self.render_dialog = RenderDialog(self)
        self.render_dialog.show()
        self.render_dialog.raise_()
        self.render_dialog.render()

    def show_usage(self):
        UsageDialog(self).exec_()

    def show_equations(self):
        EquationDialog(self).exec_()


def app_settings():
    """Editor preferences, stored in ~/.config/plot_layout/plot_layout.ini."""
    return QtCore.QSettings(QtCore.QSettings.IniFormat, QtCore.QSettings.UserScope,
                            'plot_layout', 'plot_layout')


def load_snap_settings(settings):
    raw = settings.value('snap', '')
    try:
        return SnapSettings.from_dict(json.loads(raw)) if raw else SnapSettings()
    except (TypeError, ValueError):
        return SnapSettings()


class RenderDialog(QtWidgets.QDialog):
    """Exact preview through matplotlib (slower; refreshed on demand)."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle('matplotlib rendering')
        self.resize(700, 550)
        v = QtWidgets.QVBoxLayout(self)
        self.label = QtWidgets.QLabel()
        self.label.setAlignment(Qt.AlignCenter)
        area = QtWidgets.QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(self.label)
        v.addWidget(area, 1)
        row = QtWidgets.QHBoxLayout()
        self.auto = QtWidgets.QCheckBox('Update automatically')
        self.auto.setChecked(True)
        btn = QtWidgets.QPushButton('Refresh')
        btn.clicked.connect(self.render)
        self.info = QtWidgets.QLabel()
        row.addWidget(self.auto)
        row.addWidget(self.info, 1)
        row.addWidget(btn)
        v.addLayout(row)
        self.timer = QtCore.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(400)
        self.timer.timeout.connect(self.render)

    def schedule(self):
        self.timer.start()

    def render(self):
        from ..mpl import render_skeleton
        layout = self.win.doc.layout.copy()
        target_px = max(400, self.label.width() - 20)
        dpi = max(30.0, min(600.0, target_px / (layout.width / 25.4)))
        dpr = self.devicePixelRatioF()
        buf = io.BytesIO()
        try:
            render_skeleton(layout, buf, base_dir=self.win.doc.base_dir, dpi=dpi * dpr, format='png')
        except Exception as e:
            # LaTeX errors are long: show the first lines, the rest as a tooltip.
            lines = [ln for ln in str(e).splitlines() if ln.strip()]
            self.info.setText('Error: ' + ' '.join(lines[:2])[:300])
            self.info.setToolTip(str(e))
            return
        self.info.setToolTip('')
        pm = QtGui.QPixmap()
        pm.loadFromData(buf.getvalue(), 'PNG')
        pm.setDevicePixelRatio(dpr)
        self.label.setPixmap(pm)
        self.info.setText(f'{layout.width:g} × {layout.height:g} mm at {dpi:.0f} dpi')


class EquationDialog(QtWidgets.QDialog):
    """LaTeX that typesets equations in the figure's font (plot_layout.latex)."""

    def __init__(self, win):
        super().__init__(win)
        from ..latex import equation_tex, latexit_settings
        self.setWindowTitle('LaTeX for equations')
        self.resize(720, 560)
        layout = win.doc.layout
        fixed = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont)
        v = QtWidgets.QVBoxLayout(self)
        intro = QtWidgets.QLabel(
            'For equations the figure text can\'t do (e.g. colour inside an equation), '
            'typeset them with LaTeX in the figure\'s font, then drop the PDF on the '
            'preview (or paste it with Ctrl+V). It comes in at its actual size, so the font '
            'size matches: don\'t scale it.')
        intro.setWordWrap(True)
        v.addWidget(intro)
        tabs = QtWidgets.QTabWidget()
        v.addWidget(tabs, 1)

        def page(text, note, buttons):
            w = QtWidgets.QWidget()
            lay = QtWidgets.QVBoxLayout(w)
            if note:
                lab = QtWidgets.QLabel(note)
                lab.setWordWrap(True)
                lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
                lay.addWidget(lab)
            edit = QtWidgets.QPlainTextEdit(text)
            edit.setReadOnly(True)
            edit.setFont(fixed)
            lay.addWidget(edit, 1)
            row = QtWidgets.QHBoxLayout()
            row.addStretch(1)
            for label, fn in buttons:
                b = QtWidgets.QPushButton(label)
                b.clicked.connect(fn)
                row.addWidget(b)
            lay.addLayout(row)
            return w, edit

        preamble, size = latexit_settings(layout)
        w, self.latexit_edit = page(
            preamble, f'In LaTeXiT, paste this as the preamble (Preferences → Templates, or the '
                      f'preamble pane) and set the <b>font size to {size:g} pt</b>.',
            [('Copy preamble', lambda: self._copy(self.latexit_edit))])
        tabs.addTab(w, 'LaTeXiT')
        self.latexit_size = size
        w, self.tex_edit = page(
            equation_tex(layout), 'A standalone file: replace the equation, run pdflatex, '
                                  'and insert the PDF.',
            [('Copy', lambda: self._copy(self.tex_edit)), ('Save as .tex…', self._save)])
        tabs.addTab(w, 'Standalone .tex')
        self.win = win
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        close = QtWidgets.QPushButton('Close')
        close.clicked.connect(self.accept)
        row.addWidget(close)
        v.addLayout(row)

    @staticmethod
    def _copy(edit):
        QtWidgets.QApplication.clipboard().setText(edit.toPlainText())

    def _save(self):
        base = self.win.doc.base_dir or os.getcwd()
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, 'Save LaTeX file', os.path.join(base, 'equation.tex'), 'LaTeX (*.tex)')
        if path:
            with open(path, 'w') as f:
                f.write(self.tex_edit.toPlainText())


class UsageDialog(QtWidgets.QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.setWindowTitle('Using the layout in Python')
        self.resize(760, 600)
        path = win.doc.path
        v = QtWidgets.QVBoxLayout(self)
        self.edit = edit = QtWidgets.QPlainTextEdit()
        edit.setReadOnly(True)
        edit.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        v.addWidget(edit)
        row = QtWidgets.QHBoxLayout()
        self.notebook = QtWidgets.QCheckBox('For Jupyter')
        self.notebook.setToolTip('Notebooks have no __file__: use the absolute path of the layout')

        def show_text():
            edit.setPlainText(make_template(win.doc.layout, path,
                                            default_script_path(path) if path else None,
                                            notebook=self.notebook.isChecked()))
        self.notebook.toggled.connect(show_text)
        show_text()
        copy = QtWidgets.QPushButton('Copy')
        copy.clicked.connect(lambda: QtWidgets.QApplication.clipboard().setText(edit.toPlainText()))
        save = QtWidgets.QPushButton('Save as script…')
        save.clicked.connect(lambda: win.export_template() and self.accept())
        row.addWidget(self.notebook)
        row.addWidget(save)
        close = QtWidgets.QPushButton('Close')
        close.clicked.connect(self.accept)
        row.addStretch(1)
        row.addWidget(copy)
        row.addWidget(close)
        v.addLayout(row)
