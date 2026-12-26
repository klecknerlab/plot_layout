"""The preview canvas: a QGraphicsScene in millimetres."""

import math
import os

from .qt import QtCore, QtGui, QtWidgets, Qt, Signal
from ..units import from_mm, to_mm
from ..model import ImageItem, ShapeItem, LineItem, TextItem
from . import macpasteboard, media, render
from .snap import SnapSettings, Snapper, drag_geometry, constrain_angle

QPointF, QRectF = QtCore.QPointF, QtCore.QRectF

HANDLE_PX = 7          # size of resize handles, screen pixels
GRAB_PX = 5            # tolerance for grabbing edges, screen pixels
SELECT_COLOR = QtGui.QColor(30, 120, 230)
GUIDE_COLOR = QtGui.QColor(230, 0, 160)
GRID_COLOR = QtGui.QColor(215, 225, 240)
MIN_GRID_PX = 6        # do not draw grid lines closer than this on screen

#: Resolution that dragged positions are rounded to, per display unit.
DRAG_RESOLUTION = {'mm': 0.1, 'cm': 0.01, 'in': 0.01, 'pt': 0.5}
#: Arrow-key nudge (normal, with shift), per display unit.
NUDGE = {'mm': (0.1, 1.0), 'cm': (0.01, 0.1), 'in': (0.01, 0.1), 'pt': (0.5, 5.0)}

CURSORS = {
    'l': Qt.SizeHorCursor, 'r': Qt.SizeHorCursor, 't': Qt.SizeVerCursor, 'b': Qt.SizeVerCursor,
    'tl': Qt.SizeFDiagCursor, 'br': Qt.SizeFDiagCursor,
    'tr': Qt.SizeBDiagCursor, 'bl': Qt.SizeBDiagCursor,
    'move': Qt.SizeAllCursor,
}


def round_to_unit(v_mm, unit):
    res = DRAG_RESOLUTION.get(unit, 0.1)
    return to_mm(round(from_mm(v_mm, unit) / res) * res, unit)


class PageItem(QtWidgets.QGraphicsRectItem):
    """The white page; also draws the snap grid (below all items)."""

    def __init__(self, pscene):
        super().__init__()
        self.pscene = pscene
        self.setBrush(QtGui.QColor('white'))
        pen = QtGui.QPen(QtGui.QColor(120, 120, 120), 0)
        self.setPen(pen)
        self.setZValue(-1)

    def paint(self, painter, option, widget=None):
        super().paint(painter, option, widget)
        snap = self.pscene.snap
        if not snap.show_grid or snap.grid_mm <= 0:
            return
        r = self.rect()
        step = snap.grid_mm
        # Thin out the lines when zoomed out.
        while step * self.pscene.px_per_mm < MIN_GRID_PX:
            step *= 5
        painter.setPen(QtGui.QPen(GRID_COLOR, 0))
        n = int(r.width() / step) + 1
        for i in range(n):
            x = r.left() + i * step
            painter.drawLine(QtCore.QLineF(x, r.top(), x, r.bottom()))
        n = int(r.height() / step) + 1
        for i in range(n):          # grid measured from the bottom left
            y = r.bottom() - i * step
            painter.drawLine(QtCore.QLineF(r.left(), y, r.right(), y))


class ItemGfx(QtWidgets.QGraphicsItem):
    """Graphics for one layout item.  Geometry lives in the model; during a
    drag a temporary geometry is shown and committed on release."""

    def __init__(self, pscene, item_id):
        super().__init__()
        self.pscene = pscene
        self.item_id = item_id
        self.dl = render.DisplayList()
        self.drag_geom = None
        self._drag = None
        self._bounds = QRectF()
        self._hit = QRectF()
        self._hit_path = None       # shapes and lines: their outline, instead of a rectangle
        self._shape = None
        self.setAcceptHoverEvents(True)

    # -- model access -------------------------------------------------------
    def model_item(self):
        return self.pscene.doc.layout.get(self.item_id)

    def geom(self):
        """The item's position: ``(x, y[, w, h])``, or the points of a shape or lines."""
        if self.drag_geom is not None:
            return self.drag_geom
        item = self.model_item()
        if item.HAS_POINTS:
            return [tuple(p) for p in item.get_points()]
        return tuple(getattr(item, k) for k in item.GEOM)

    def _scene_points(self):
        """Scene positions of the points of a shape or lines."""
        H = self.pscene.ctx.H
        return [QPointF(x, H - y) for x, y in self.geom()]

    # -- building -----------------------------------------------------------
    def rebuild(self):
        item = self.model_item()
        if item is None:
            return
        ctx = self.pscene.ctx
        self.dl = render.build_item(ctx, item, self.geom())
        self._hit_path = None
        if item.HAS_BOX:
            hit = render.scene_rect(ctx, self.geom())
        elif item.HAS_POINTS:
            pts = self._scene_points()
            hit = QtGui.QPolygonF(pts).boundingRect()
            if isinstance(item, ShapeItem):
                path = render.shape_scene_path(ctx, item, self.geom())
            else:
                path = QtGui.QPainterPath()
                for a, b in zip(pts[0::2], pts[1::2]):
                    path.moveTo(a)
                    path.lineTo(b)
            self._hit_path = path
        else:
            hit = QRectF(self.dl.bounds)
        margin = (HANDLE_PX + 2) / max(self.pscene.px_per_mm, 1e-3)
        self.prepareGeometryChange()
        self._hit = hit
        self._shape = self._points_shape(item) if self._hit_path is not None else None
        self._bounds = self.dl.bounds.united(hit).adjusted(-margin, -margin, margin, margin)
        self.update()

    def boundingRect(self):
        return self._bounds

    def shape(self):
        if self._shape is not None:
            return self._shape
        tol = GRAB_PX / max(self.pscene.px_per_mm, 1e-3)
        path = QtGui.QPainterPath()
        path.addRect(self._hit.adjusted(-tol, -tol, tol, tol))
        return path

    def _points_shape(self, item):
        """Where a shape or lines can be grabbed: the shape (or the lines),
        widened by the grab tolerance, plus the point handles."""
        tol = GRAB_PX / max(self.pscene.px_per_mm, 1e-3)
        stroker = QtGui.QPainterPathStroker()
        width = item.width * render.PT if isinstance(item, LineItem) else 0.0
        stroker.setWidth(max(2 * tol, width + tol))
        stroke = stroker.createStroke(self._hit_path)
        path = stroke if isinstance(item, LineItem) else self._hit_path.united(stroke)
        r = HANDLE_PX / max(self.pscene.px_per_mm, 1e-3)
        for p in self._scene_points():
            handle = QtGui.QPainterPath()
            handle.addEllipse(p, r, r)
            path = path.united(handle)     # (adding it would cut a hole where they overlap)
        return path

    # -- painting -----------------------------------------------------------
    def paint(self, painter, option, widget=None):
        self.dl.paint(painter)
        if self.pscene.show_extents and self.model_item().HAS_BOX \
                and not isinstance(self.model_item(), ImageItem):
            pen = QtGui.QPen(QtGui.QColor(160, 160, 160), 0, Qt.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(self.dl.extent)
        if self.pscene.selected == self.item_id and self._hit_path is not None:
            painter.setPen(QtGui.QPen(SELECT_COLOR, 0))
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(self._hit_path)
            pts = self._scene_points()
            if isinstance(self.model_item(), ShapeItem):
                painter.setPen(QtGui.QPen(SELECT_COLOR, 0, Qt.DashLine))
                painter.drawLine(pts[0], pts[1])
                painter.setPen(QtGui.QPen(SELECT_COLOR, 0))
            painter.setBrush(QtGui.QColor('white'))
            r = HANDLE_PX / 2 / max(self.pscene.px_per_mm, 1e-3)
            for p in pts:
                painter.drawEllipse(p, r, r)
        elif self.pscene.selected == self.item_id:
            pen = QtGui.QPen(SELECT_COLOR, 0)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(self._hit)
            if self.model_item().HAS_BOX:
                hs = HANDLE_PX / max(self.pscene.px_per_mm, 1e-3)
                painter.setBrush(QtGui.QColor('white'))
                for p in self._handle_points().values():
                    painter.drawRect(QRectF(p.x() - hs / 2, p.y() - hs / 2, hs, hs))

    def _handle_points(self):
        r = self._hit
        c = r.center()
        return {'tl': r.topLeft(), 't': QPointF(c.x(), r.top()), 'tr': r.topRight(),
                'r': QPointF(r.right(), c.y()), 'br': r.bottomRight(),
                'b': QPointF(c.x(), r.bottom()), 'bl': r.bottomLeft(), 'l': QPointF(r.left(), c.y())}

    def handle_at(self, pos):
        item = self.model_item()
        if item is None:
            return None
        if item.HAS_POINTS:
            # The nearest point within reach (an index), else the whole item.
            r = HANDLE_PX / max(self.pscene.px_per_mm, 1e-3)
            dists = [math.hypot(pos.x() - p.x(), pos.y() - p.y()) for p in self._scene_points()]
            i = min(range(len(dists)), key=dists.__getitem__) if dists else None
            return i if i is not None and dists[i] <= r else 'move'
        if not item.HAS_BOX:
            return 'move'
        tol = GRAB_PX / max(self.pscene.px_per_mm, 1e-3)
        r = self._hit
        if not r.adjusted(-tol, -tol, tol, tol).contains(pos):
            return None
        h = ''
        if abs(pos.y() - r.top()) <= tol:
            h += 't'
        elif abs(pos.y() - r.bottom()) <= tol:
            h += 'b'
        if abs(pos.x() - r.left()) <= tol:
            h += 'l'
        elif abs(pos.x() - r.right()) <= tol:
            h += 'r'
        if h in ('tl', 'tr', 'bl', 'br'):
            return h
        # Thin items (e.g. colorbars) would be all edge: until selected, grab to move.
        big = r.width() > 4 * tol and r.height() > 4 * tol
        if h and (big or self.pscene.selected == self.item_id):
            return h
        return 'move'

    # -- interaction --------------------------------------------------------
    def hoverMoveEvent(self, event):
        h = self.handle_at(event.pos())
        # A point of a shape or lines is an index.
        self.setCursor(Qt.CrossCursor if isinstance(h, int) else CURSORS.get(h, Qt.ArrowCursor))

    def hoverLeaveEvent(self, event):
        self.unsetCursor()

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            event.ignore()
            return
        self.pscene.select(self.item_id)
        handle = self.handle_at(event.pos())
        layout = self.pscene.doc.layout
        unit = layout.display_unit
        snapper = Snapper(layout, self.item_id, self.pscene.snap, self.pscene.px_per_mm,
                          lambda v: round_to_unit(v, unit))
        self._drag = ('move' if handle is None else handle, event.scenePos(), self.geom(), snapper)
        event.accept()

    def mouseMoveEvent(self, event):
        if self._drag is None:
            return
        handle, start, g0, snapper = self._drag
        item = self.model_item()
        d = event.scenePos() - start
        dx, dy = d.x(), -d.y()      # model y points up
        mods = event.modifiers()
        if item.HAS_POINTS and handle != 'move':
            # Shift: the direction from the partner point (the other end of the
            # arrow or line) goes in steps of 45°, without snapping.
            shift = bool(mods & Qt.ShiftModifier)
            snapper.begin(disabled=shift or bool(mods & Qt.AltModifier))
            g = drag_geometry(item, handle, g0, dx, dy, snapper)
            if shift:
                g[handle] = constrain_angle(g0[item.partner(handle)], g[handle])
            self.drag_geom = g
            self.pscene.set_guides(snapper.guides)
            self.rebuild()
            msg = self.pscene.describe(item, self.drag_geom)
            if snapper.guides:
                msg += '   snapped to: ' + ', '.join(g.label for g in snapper.guides)
            self.pscene.status.emit(msg)
            return
        if mods & Qt.ShiftModifier and handle == 'move':
            if abs(dx) > abs(dy):
                dy = 0.0
            else:
                dx = 0.0
        # Alt (Option on macOS) temporarily disables snapping.
        snapper.begin(disabled=bool(mods & Qt.AltModifier))
        self.drag_geom = drag_geometry(item, handle, g0, dx, dy, snapper)
        if mods & Qt.ShiftModifier and handle == 'move' and item.HAS_POINTS:
            # Keep the constrained coordinates exactly where they were.
            self.drag_geom = [(p0[0] if dx == 0.0 else p[0], p0[1] if dy == 0.0 else p[1])
                              for p, p0 in zip(self.drag_geom, g0)]
            snapper.guides = [gd for gd in snapper.guides
                              if (gd.axis == 'x' and dx != 0.0) or (gd.axis == 'y' and dy != 0.0)]
        elif mods & Qt.ShiftModifier and handle == 'move':
            # Keep the constrained coordinate exactly where it was.
            g = list(self.drag_geom)
            if dx == 0.0:
                g[0] = g0[0]
            if dy == 0.0:
                g[1] = g0[1]
            self.drag_geom = tuple(g)
            snapper.guides = [gd for gd in snapper.guides
                              if (gd.axis == 'x' and dx != 0.0) or (gd.axis == 'y' and dy != 0.0)]
        self.pscene.set_guides(snapper.guides)
        self.rebuild()
        msg = self.pscene.describe(item, self.drag_geom)
        if snapper.guides:
            msg += '   snapped to: ' + ', '.join(g.label for g in snapper.guides)
        self.pscene.status.emit(msg)

    def mouseReleaseEvent(self, event):
        if self._drag is None:
            return
        self.pscene.set_guides([])
        geom, self.drag_geom, self._drag = self.drag_geom, None, None
        item = self.model_item()
        if geom is None or item is None:
            return
        iid = self.item_id
        if item.HAS_POINTS:
            def fn(layout):
                layout.get(iid).set_points(geom)
            old = item.get_points()
            d = [(a[0] - b[0], a[1] - b[1]) for a, b in zip(geom, old)]
            moved = all(abs(e[0] - d[0][0]) < 1e-9 and abs(e[1] - d[0][1]) < 1e-9 for e in d)
            verb = 'Move' if moved else 'Change'
        else:
            keys = item.GEOM

            def fn(layout):
                it = layout.get(iid)
                for k, v in zip(keys, geom):
                    setattr(it, k, v)
            verb = 'Move' if self._is_move(keys, geom, item) else 'Resize'
        self.pscene.doc.edit(f'{verb} {item.name}', fn)
        self.rebuild()

    @staticmethod
    def _is_move(keys, geom, item):
        return len(keys) == 2 or all(abs(v - getattr(item, k)) < 1e-9
                                     for k, v in zip(keys[2:], geom[2:]))


class PreviewScene(QtWidgets.QGraphicsScene):
    #: Emitted with the selected item id (or None for the figure).
    selection_changed = Signal(object)
    status = Signal(str)

    def __init__(self, doc, media, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.media = media
        self.gfx = {}
        self.selected = None
        self.show_extents = True
        self.px_per_mm = 4.0
        self._fonts = None
        self._font_key = None
        self.ctx = None
        self.snap = SnapSettings()
        self.guides = []
        self.page = PageItem(self)
        self.addItem(self.page)

    # -- sync with the model --------------------------------------------------
    def sync(self):
        layout = self.doc.layout
        s = layout.style
        key = (s.font_family, s.font_names, s.usetex, s.usetex and s.latex_preamble)
        if key != self._font_key:
            self._fonts = render.Fonts(s)
            self._font_key = key
        self.ctx = render.Context(layout, self._fonts, self.media, self.doc.base_dir)

        W, H = layout.width, layout.height
        self.page.setRect(0, 0, W, H)
        m = 0.25 * max(W, H) + 10
        self.setSceneRect(QRectF(-m, -m, W + 2 * m, H + 2 * m))

        ids = [item.id for item in layout.items]
        for iid in list(self.gfx):
            if iid not in ids:
                g = self.gfx.pop(iid)
                self.removeItem(g)
        for z, item in enumerate(layout.items):
            iid = item.id
            g = self.gfx.get(iid)
            if g is None:
                g = self.gfx[iid] = ItemGfx(self, iid)
                self.addItem(g)
            # As in matplotlib: shapes and lines, and then text (figure-level
            # artists) are drawn above all axes, whatever their place in the list.
            layer = 2 if isinstance(item, TextItem) else 1 if item.HAS_POINTS else 0
            g.setZValue(z + 1 + layer * len(ids))
            if g.drag_geom is None:
                g.rebuild()
        if self.selected is not None and self.selected not in self.gfx:
            self.select(None)
        self.update()

    def set_guides(self, guides):
        if guides or self.guides:
            self.guides = list(guides)
            self.update()

    def set_px_per_mm(self, v):
        if abs(v - self.px_per_mm) > 1e-6:
            self.px_per_mm = v
            for g in self.gfx.values():
                g.rebuild()

    def select(self, item_id, emit=True):
        if item_id == self.selected:
            return
        old, self.selected = self.selected, item_id
        for iid in (old, item_id):
            if iid in self.gfx:
                self.gfx[iid].update()
        if emit:
            self.selection_changed.emit(item_id)

    def describe(self, item, geom):
        unit = self.doc.layout.display_unit
        f = lambda v: f'{from_mm(v, unit):.4g}'
        if isinstance(item, ShapeItem):
            (x, y), (x2, y2) = geom
            dx, dy = x2 - x, y2 - y
            if item.kind == 'box':
                size = f'{f(abs(dx))} x {f(abs(dy))} {unit}'
            elif item.kind == 'arrow':
                size = f'length {f(math.hypot(dx, dy))} {unit}, angle {math.degrees(math.atan2(dy, dx)):.0f}°'
            else:
                size = f'diameter {f(math.hypot(dx, dy))} {unit}'
            return f'{item.name}: ({f(x)}, {f(y)}) to ({f(x2)}, {f(y2)}) {unit}   ({size})'
        if isinstance(item, LineItem):
            xs, ys = [p[0] for p in geom], [p[1] for p in geom]
            return (f'{item.name}: {len(geom) // 2} line(s) from x={f(min(xs))} to {f(max(xs))}, '
                    f'y={f(min(ys))} to {f(max(ys))} {unit}')
        if len(geom) == 4:
            x, y, w, h = geom
            return (f'{item.name}: x={f(x)}, y={f(y)}, w={f(w)}, h={f(h)} {unit}   '
                    f'(right={f(x + w)}, top={f(y + h)})')
        return f'{item.name}: x={f(geom[0])}, y={f(geom[1])} {unit}'

    # -- events -------------------------------------------------------------
    def mousePressEvent(self, event):
        views = self.views()
        t = views[0].transform() if views else QtGui.QTransform()
        under = self.itemAt(event.scenePos(), t)
        if under is None or under is self.page:
            self.select(None)
        super().mousePressEvent(event)

    def drawForeground(self, painter, rect):
        # Dim everything outside the page: matplotlib clips it.
        if self.ctx is None:
            return
        outside = QtGui.QPainterPath()
        outside.addRect(rect.united(self.sceneRect()))
        page = QtGui.QPainterPath()
        page.addRect(self.page.rect())
        painter.fillPath(outside.subtracted(page), QtGui.QColor(110, 110, 110, 90))
        # Snap guides (model coordinates -> scene: Y = H - y).
        if self.guides:
            pen = QtGui.QPen(GUIDE_COLOR, 0, Qt.DashLine)
            painter.setPen(pen)
            sr = self.sceneRect()
            H = self.doc.layout.height
            for g in self.guides:
                if g.axis == 'x':
                    painter.drawLine(QtCore.QLineF(g.value, sr.top(), g.value, sr.bottom()))
                else:
                    painter.drawLine(QtCore.QLineF(sr.left(), H - g.value, sr.right(), H - g.value))


class PreviewView(QtWidgets.QGraphicsView):
    #: Mouse position in model mm (x, y from bottom left).
    mouse_moved = Signal(float, float)
    zoom_changed = Signal(float)
    #: Files dropped on the preview: (paths, (x, y) drop point in model mm).
    files_dropped = Signal(list, object)

    def __init__(self, pscene, parent=None):
        super().__init__(pscene, parent)
        self.pscene = pscene
        self.auto_fit = True
        self.setRenderHints(QtGui.QPainter.Antialiasing | QtGui.QPainter.TextAntialiasing
                            | QtGui.QPainter.SmoothPixmapTransform)
        self.setViewportUpdateMode(QtWidgets.QGraphicsView.FullViewportUpdate)
        self.setBackgroundBrush(QtGui.QColor(185, 185, 185))
        self.setMouseTracking(True)
        self.setTransformationAnchor(QtWidgets.QGraphicsView.AnchorUnderMouse)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAcceptDrops(True)

    # -- drag and drop of files ----------------------------------------------
    # Handled here (not passed to the scene, which would refuse the drag).
    # Files, or PDF/image data dragged from another app (e.g. LaTeXiT).
    def dragEnterEvent(self, event):
        if media.mime_has_media(event.mimeData(), macpasteboard.DRAG):
            event.acceptProposedAction()
        else:
            event.ignore()

    dragMoveEvent = dragEnterEvent

    def dropEvent(self, event):
        files = media.mime_media_files(event.mimeData(), macpasteboard.DRAG)
        if not files:
            event.ignore()
            return
        event.acceptProposedAction()
        p = self.mapToScene(event.pos())
        self.files_dropped.emit(files, (p.x(), self.pscene.doc.layout.height - p.y()))

    # -- zoom ---------------------------------------------------------------
    def fit(self):
        self.auto_fit = True
        r = self.pscene.page.rect()
        if r.isEmpty():
            return
        m = 0.08 * max(r.width(), r.height()) + 5
        self.fitInView(r.adjusted(-m, -m, m, m), Qt.KeepAspectRatio)
        self._zoomed()

    def zoom(self, factor):
        self.auto_fit = False
        self.scale(factor, factor)
        self._zoomed()

    def set_actual_size(self):
        """Zoom so that 1 mm on screen is 1 mm on the page (approximately)."""
        self.auto_fit = False
        px_per_mm = self.logicalDpiX() / 25.4
        self.setTransform(QtGui.QTransform.fromScale(px_per_mm, px_per_mm))
        self._zoomed()

    def _zoomed(self):
        s = self.transform().m11()
        self.pscene.set_px_per_mm(s)
        self.zoom_changed.emit(s)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.auto_fit:
            self.fit()

    def wheelEvent(self, event):
        if event.modifiers() & (Qt.ControlModifier | Qt.MetaModifier):
            d = event.angleDelta().y()
            if d:
                self.zoom(1.15 ** (d / 120))
            event.accept()
        else:
            super().wheelEvent(event)

    def mouseMoveEvent(self, event):
        p = self.mapToScene(event.pos())
        self.mouse_moved.emit(p.x(), self.pscene.doc.layout.height - p.y())
        super().mouseMoveEvent(event)

    def keyPressEvent(self, event):
        sel = self.pscene.selected
        doc = self.pscene.doc
        key = event.key()
        if sel is not None and key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            unit = doc.layout.display_unit
            small, big = NUDGE.get(unit, (0.1, 1.0))
            step = to_mm(big if event.modifiers() & Qt.ShiftModifier else small, unit)
            dx = {Qt.Key_Left: -step, Qt.Key_Right: step}.get(key, 0.0)
            dy = {Qt.Key_Down: -step, Qt.Key_Up: step}.get(key, 0.0)

            def fn(layout):
                layout.get(sel).translate(dx, dy)
            item = doc.layout.get(sel)
            doc.edit(f'Nudge {item.name}', fn, merge_key=f'nudge.{sel}')
            g = self.pscene.gfx.get(sel)
            if g is not None:
                self.pscene.status.emit(self.pscene.describe(doc.layout.get(sel), g.geom()))
            event.accept()
            return
        if sel is not None and key in (Qt.Key_Delete, Qt.Key_Backspace):
            item = doc.layout.get(sel)
            doc.edit(f'Delete {item.name}', lambda layout: layout.remove(sel))
            event.accept()
            return
        super().keyPressEvent(event)
