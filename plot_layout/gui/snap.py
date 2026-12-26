"""Snapping for drag/resize in the preview.

Pure geometry (no Qt), in model coordinates: mm, origin at the bottom left.

While dragging, the moving edges (and, for a move, the centre) of an item are
snapped to:

* the edges and centres of other items and of the page ("items"),
* edges that would give the item the same width/height as another item
  (resizing only), and
* a regular grid, measured from the bottom left of the figure.

A snap to items/page wins if it is within the tolerance; otherwise the value
is rounded to the grid (if enabled) or to the display unit's resolution.

Shapes and lines snap the dragged point (or, when moved, the edges and
centre of the box around their points) the same way, and other items snap to
their points.
"""

import math
from dataclasses import dataclass, asdict, fields

from ..model import ImageItem, ShapeItem

MIN_SIZE_MM = 0.5


@dataclass
class SnapSettings:
    enabled: bool = True
    to_items: bool = True
    to_grid: bool = True
    grid_mm: float = 1.0
    show_grid: bool = False
    #: Snap distance to items, in screen pixels.
    tolerance_px: float = 6.0

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        out = cls()
        for f in fields(cls):
            if f.name in d:
                try:
                    setattr(out, f.name, type(getattr(out, f.name))(d[f.name]))
                except (TypeError, ValueError):
                    pass
        return out


@dataclass
class Guide:
    """A snap that took effect: a vertical ('x') or horizontal ('y') line."""
    axis: str
    value: float
    label: str


class Targets:
    """Snap targets from everything except the dragged item."""

    def __init__(self, layout, exclude_id):
        W, H = layout.width, layout.height
        self.xs = [(0.0, 'page left'), (W / 2, 'page centre'), (W, 'page right')]
        self.ys = [(0.0, 'page bottom'), (H / 2, 'page centre'), (H, 'page top')]
        self.widths = []
        self.heights = []
        for item in layout.items:
            if item.id == exclude_id:
                continue
            if item.HAS_BOX:
                n = item.name
                self.xs += [(item.x, f'{n} left'), (item.x + item.w / 2, f'{n} centre'),
                            (item.x + item.w, f'{n} right')]
                self.ys += [(item.y, f'{n} bottom'), (item.y + item.h / 2, f'{n} centre'),
                            (item.y + item.h, f'{n} top')]
                self.widths.append((item.w, f'width of {n}'))
                self.heights.append((item.h, f'height of {n}'))
            elif item.HAS_POINTS:
                for i, (x, y) in enumerate(item.get_points()):
                    what = point_name(item, i)
                    self.xs.append((x, f'{item.name} {what}'))
                    self.ys.append((y, f'{item.name} {what}'))
            else:
                self.xs.append((item.x, f'{item.name}'))
                self.ys.append((item.y, f'{item.name}'))


def _best(candidates, targets, tol):
    """Smallest shift (within ``tol``) moving one of ``candidates`` onto a target.

    ``candidates`` are values; ``targets`` are ``(value, label)``.  Returns
    ``(shift, [(target_value, label), ...])`` listing every target that lines
    up after the shift, or ``None``.
    """
    best = None
    for c in candidates:
        for t, _label in targets:
            d = t - c
            if abs(d) <= tol and (best is None or abs(d) < abs(best)):
                best = d
    if best is None:
        return None
    hits = []
    for t, label in targets:
        if any(abs(c + best - t) < 1e-6 for c in candidates) and (t, label) not in hits:
            hits.append((t, label))
    return best, hits


class Snapper:
    """Created when a drag starts; ``begin()`` is called before each move step."""

    def __init__(self, layout, item_id, settings, px_per_mm, round_fn):
        self.settings = settings
        self.tol = settings.tolerance_px / max(px_per_mm, 1e-6)
        self.round_fn = round_fn                  # fallback rounding (display-unit resolution)
        self._targets = Targets(layout, item_id) if settings.to_items else None
        self.active = settings.enabled
        self.guides = []

    def begin(self, disabled=False):
        """Start a move step; ``disabled`` suspends snapping (e.g. Alt held)."""
        self.active = self.settings.enabled and not disabled
        self.guides = []

    @property
    def targets(self):
        return self._targets if self.active else None

    def _grid(self, v):
        g = self.settings.grid_mm
        return round(v / g) * g

    def _fallback(self, v):
        if self.active and self.settings.to_grid and self.settings.grid_mm > 0:
            return self._grid(v)
        return self.round_fn(v)

    def snap_move(self, axis, start, size):
        """Snap a box (or point, size=0) starting at ``start`` along ``axis``."""
        if self.targets is not None:
            targets = self.targets.xs if axis == 'x' else self.targets.ys
            cands = [start] if size == 0 else [start, start + size / 2, start + size]
            hit = _best(cands, targets, self.tol)
            if hit is not None:
                self.guides += [Guide(axis, t, label) for t, label in hit[1]]
                return start + hit[0]
        return self._fallback(start)

    def snap_edge(self, axis, edge, fixed, is_max):
        """Snap a moving edge.  ``fixed`` is the opposite (stationary) edge;
        ``is_max`` is true for the right/top edge."""
        if self.targets is not None:
            if axis == 'x':
                targets, sizes = list(self.targets.xs), self.targets.widths
            else:
                targets, sizes = list(self.targets.ys), self.targets.heights
            # Edges that would make the item the same size as another one.
            sign = 1.0 if is_max else -1.0
            targets += [(fixed + sign * s, label) for s, label in sizes]
            hit = _best([edge], targets, self.tol)
            if hit is not None:
                self.guides += [Guide(axis, t, label) for t, label in hit[1]]
                return edge + hit[0]
        return self._fallback(edge)


def drag_geometry(item, handle, g0, dx, dy, snapper):
    """New geometry for ``item`` dragged by ``(dx, dy)`` mm from geometry ``g0``.

    ``handle`` is 'move' or a combination of 'l'/'r' and 't'/'b'.  For shapes
    and lines, the geometry is their list of points and ``handle`` is 'move'
    or the index of the dragged point.
    """
    if item.HAS_POINTS:
        pts = [tuple(p) for p in g0]
        if handle == 'move':
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            sx = snapper.snap_move('x', min(xs) + dx, max(xs) - min(xs)) - min(xs)
            sy = snapper.snap_move('y', min(ys) + dy, max(ys) - min(ys)) - min(ys)
            return [(x + sx, y + sy) for x, y in pts]
        x, y = pts[handle]
        pts[handle] = (snapper.snap_move('x', x + dx, 0.0), snapper.snap_move('y', y + dy, 0.0))
        return pts
    if not item.HAS_BOX:
        return (snapper.snap_move('x', g0[0] + dx, 0.0), snapper.snap_move('y', g0[1] + dy, 0.0))

    x, y, w, h = g0
    if handle == 'move':
        return (snapper.snap_move('x', x + dx, w), snapper.snap_move('y', y + dy, h), w, h)

    right, top = x + w, y + h
    if 'l' in handle:
        x = min(snapper.snap_edge('x', x + dx, right, False), right - MIN_SIZE_MM)
        w = right - x
    if 'r' in handle:
        w = max(snapper.snap_edge('x', right + dx, x, True) - x, MIN_SIZE_MM)
    if 'b' in handle:
        y = min(snapper.snap_edge('y', y + dy, top, False), top - MIN_SIZE_MM)
        h = top - y
    if 't' in handle:
        h = max(snapper.snap_edge('y', top + dy, y, True) - y, MIN_SIZE_MM)

    if isinstance(item, ImageItem) and item.lock_aspect and item.aspect > 0:
        if any(c in handle for c in 'lr'):
            h = w * item.aspect
            if 'b' in handle:
                y = top - h
            # The other dimension follows the aspect ratio: drop its guides.
            snapper.guides = [g for g in snapper.guides if g.axis == 'x']
        else:
            w = h / item.aspect
            if 'l' in handle:
                x = right - w
            snapper.guides = [g for g in snapper.guides if g.axis == 'y']
    return (x, y, w, h)


def point_name(item, i):
    """How snap guides name point ``i`` of a shape or line item."""
    if isinstance(item, ShapeItem):
        if item.kind == 'arrow':
            return ('start', 'tip')[i]
        return ('corner', 'corner')[i] if item.kind == 'box' else 'edge'
    return 'end'


def constrain_angle(fixed, moving, step_deg=45.0):
    """Turn ``moving`` about ``fixed`` so the direction between them is a
    multiple of ``step_deg``, keeping their distance."""
    dx, dy = moving[0] - fixed[0], moving[1] - fixed[1]
    L = math.hypot(dx, dy)
    if L == 0:
        return tuple(moving)
    a = math.radians(round(math.degrees(math.atan2(dy, dx)) / step_deg) * step_deg)
    return (fixed[0] + L * math.cos(a), fixed[1] + L * math.sin(a))
