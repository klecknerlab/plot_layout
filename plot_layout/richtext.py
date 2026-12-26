"""A matplotlib Text that shows ``*italic*``, ``**bold**`` and ``***both***``.

matplotlib draws one :class:`~matplotlib.text.Text` in a single style.
:class:`RichText` splits each line into styled runs (see
:mod:`plot_layout.markup`) and draws them one after another, using
matplotlib's own rules for line spacing, alignment and rotation.  Text
without markup is drawn by :class:`~matplotlib.text.Text` itself, so it looks
exactly as before.

It is a normal Text otherwise: ``set_text``, ``set_color``, ``set_fontsize``
and so on work, and the markup is applied when it is drawn.

With ``usetex``, LaTeX typesets each run separately, wrapped in
``\\textit{...}``/``\\textbf{...}``, since TeX ignores the font weight and
style.  For the same reason a bold or italic RichText without markup is
wrapped as a whole.
"""

import numpy as np
from matplotlib import artist
from matplotlib.font_manager import weight_dict
from matplotlib.text import Text
from matplotlib.transforms import Affine2D, Bbox

from . import markup

__all__ = ['RichText', 'add_rich_text']


class RichText(Text):
    """A :class:`~matplotlib.text.Text` with ``*italic*`` and ``**bold**`` markup."""

    def _rich_lines(self):
        text = self.get_text()
        if not text or not markup.has_markup(text):
            return None
        return markup.parse(text)

    def _own_style(self):
        """``(bold, italic)`` of the Text's own font."""
        weight = self.get_weight()
        bold = (weight_dict.get(weight, 400) if isinstance(weight, str) else weight) >= 600
        return bold, self.get_style() in ('italic', 'oblique')

    def _preprocess_math(self, s):
        # Text calls this per line.  TeX ignores the font weight and style,
        # so with usetex apply them as LaTeX.  (Text with markup is drawn by
        # _rich_layout/draw instead.)
        if self.get_usetex() and s.strip():
            return markup.to_latex([(s, False, False)], *self._own_style()), 'TeX'
        return super()._preprocess_math(s)

    def _tex_space(self, renderer, fp, bold, italic):
        """Width of an interword space in TeX (which drops spaces at the ends)."""
        key = (fp.get_size_in_points(), bold, italic)
        cache = self.__dict__.setdefault('_tex_spaces', {})
        if key not in cache:
            w1 = renderer.get_text_width_height_descent(markup.to_latex([('x x', bold, italic)]), fp, ismath='TeX')[0]
            w0 = renderer.get_text_width_height_descent(markup.to_latex([('xx', bold, italic)]), fp, ismath='TeX')[0]
            cache[key] = w1 - w0
        return cache[key]

    def _run_props(self, bold, italic):
        fp = self._fontproperties.copy()
        if bold:
            fp.set_weight('bold')
        if italic:
            fp.set_style('italic')
        return fp

    # -- layout -------------------------------------------------------------
    def _get_layout(self, renderer):
        lines = self._rich_lines()
        if lines is None:
            self._runs = None
            return super()._get_layout(renderer)
        bbox, info, descent, runs = self._rich_layout(renderer, lines)
        self._runs = runs
        return bbox, info, descent

    def _rich_layout(self, renderer, lines):
        """Like ``Text._get_layout``, with each line made of styled runs.

        Also returns the runs as ``(text, ismath, fontprops, dx, dy)``, offsets
        in display units from the text's position.
        """
        usetex = self.get_usetex()
        _, lp_h, lp_d = renderer.get_text_width_height_descent('lp', self._fontproperties,
                                                               ismath='TeX' if usetex else False)
        own_bold, own_italic = self._own_style()
        min_dy = (lp_h - lp_d) * self._linespacing
        thisy = 0.0
        ws, hs, ys, line_runs = [], [], [], []
        baseline = d = 0.0
        for i, runs in enumerate(lines):
            measured = []
            w = h = d = 0.0
            for text, bold, italic in runs:
                fp = self._run_props(bold, italic)
                if usetex:
                    # One TeX string per run; edge spaces measured separately.
                    bold, italic = bold or own_bold, italic or own_italic
                    core = text.strip(' ')
                    if not core:
                        w += len(text) * self._tex_space(renderer, fp, bold, italic)
                        continue
                    lead = len(text) - len(text.lstrip(' '))
                    trail = len(text) - len(text.rstrip(' '))
                    space = self._tex_space(renderer, fp, bold, italic) if lead or trail else 0.0
                    clean = markup.to_latex([(core, bold, italic)])
                    rw, rh, rd = renderer.get_text_width_height_descent(clean, fp, ismath='TeX')
                    w += lead * space
                    measured.append((clean, 'TeX', fp, w))
                    w += rw + trail * space
                    h = max(h, rh)
                    d = max(d, rd)
                    continue
                pieces = markup.split_math(text)
                has_math = any(m for _, m in pieces)
                # Math and plain text are measured and drawn separately: mathtext
                # ignores a trailing space, which would glue runs together.
                for piece, is_math in pieces:
                    if is_math:
                        clean, ismath = self._preprocess_math(piece)
                    else:   # as in a string with math, \$ shows as $
                        clean, ismath = (piece.replace('\\$', '$') if has_math else piece), False
                    if not clean:
                        continue
                    rw, rh, rd = renderer.get_text_width_height_descent(clean, fp, ismath=ismath)
                    measured.append((clean, ismath, fp, w))
                    w += rw
                    h = max(h, rh)
                    d = max(d, rd)
            h = max(h, lp_h)
            d = max(d, lp_d)
            ws.append(w)
            hs.append(h)
            baseline = (h - d) - thisy
            if i == 0:
                thisy = -(h - d)
            else:
                thisy -= max(min_dy, (h - d) * self._linespacing)
            ys.append(thisy)
            line_runs.append(measured)
            thisy -= d
        descent = d

        width = max(ws)
        xmin, xmax, ymax, ymin = 0.0, width, 0.0, ys[-1] - descent
        M = Affine2D().rotate_deg(self.get_rotation())
        malign = self._get_multialignment()
        frac = {'left': 0.0, 'center': 0.5, 'right': 1.0}.get(malign, 0.0)
        line_x = [(width - w) * frac for w in ws]

        corners_horiz = np.array([(xmin, ymin), (xmin, ymax), (xmax, ymax), (xmax, ymin)])
        corners = M.transform(corners_horiz)
        xmin, xmax = corners[:, 0].min(), corners[:, 0].max()
        ymin, ymax = corners[:, 1].min(), corners[:, 1].max()
        width, height = xmax - xmin, ymax - ymin

        halign, valign = self._horizontalalignment, self._verticalalignment
        if self.get_rotation_mode() != 'anchor':
            offsetx = {'center': (xmin + xmax) / 2, 'right': xmax}.get(halign, xmin)
            offsety = {'center': (ymin + ymax) / 2, 'top': ymax, 'baseline': ymin + descent,
                       'center_baseline': ymin + height - baseline / 2.0}.get(valign, ymin)
        else:
            xmin1, ymin1 = corners_horiz[0]
            xmax1, ymax1 = corners_horiz[2]
            offsetx = {'center': (xmin1 + xmax1) / 2.0, 'right': xmax1}.get(halign, xmin1)
            offsety = {'center': (ymin1 + ymax1) / 2.0, 'top': ymax1,
                       'baseline': ymax1 - baseline,
                       'center_baseline': ymax1 - baseline / 2.0}.get(valign, ymin1)
            offsetx, offsety = M.transform((offsetx, offsety))
        bbox = Bbox.from_bounds(xmin - offsetx, ymin - offsety, width, height)

        runs = []
        for lx, y, measured in zip(line_x, ys, line_runs):
            for clean, ismath, fp, rx in measured:
                dx, dy = M.transform((lx + rx, y)) - (offsetx, offsety)
                runs.append((clean, ismath, fp, dx, dy))
        # Per line, as Text._get_layout returns it (used e.g. for bbox patches).
        line_xy = M.transform(np.column_stack([line_x, ys])) - (offsetx, offsety)
        info = list(zip(self.get_text().split('\n'), zip(ws, hs), *line_xy.T))
        return bbox, info, descent, runs

    # -- drawing ------------------------------------------------------------
    @artist.allow_rasterization
    def draw(self, renderer):
        if renderer is not None:
            self._renderer = renderer
        if not self.get_visible() or self._rich_lines() is None:
            return super().draw(renderer)

        renderer.open_group('text', self.get_gid())
        self._get_layout(renderer)
        posx, posy = self.get_transform().transform(self.get_unitless_position())
        if not (np.isfinite(posx) and np.isfinite(posy)):
            renderer.close_group('text')
            return
        canvash = renderer.get_canvas_width_height()[1]
        if self._bbox_patch:
            self.update_bbox_position_size(renderer)
            self._bbox_patch.draw(renderer)

        gc = renderer.new_gc()
        gc.set_foreground(self.get_color())
        gc.set_alpha(self.get_alpha())
        gc.set_url(self._url)
        gc.set_antialiased(self._antialiased)
        self._set_gc_clip(gc)
        if self.get_path_effects():
            from matplotlib.patheffects import PathEffectRenderer
            textrenderer = PathEffectRenderer(self.get_path_effects(), renderer)
        else:
            textrenderer = renderer
        angle = self.get_rotation()
        for clean, ismath, fp, dx, dy in self._runs:
            x, y = posx + dx, posy + dy
            if renderer.flipy():
                y = canvash - y
            if ismath == 'TeX':
                textrenderer.draw_tex(gc, x, y, clean, fp, angle, mtext=None)
            else:
                textrenderer.draw_text(gc, x, y, clean, fp, angle, ismath=ismath, mtext=None)
        gc.restore()
        renderer.close_group('text')
        self.stale = False


def add_rich_text(fig, x, y, s, **kwargs):
    """Like ``fig.text(x, y, s, ...)`` (figure fractions), with markup."""
    kwargs.setdefault('transform', fig.transSubfigure)
    t = RichText(x, y, s, **kwargs)
    return fig.add_artist(t)
