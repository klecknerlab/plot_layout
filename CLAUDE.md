# CLAUDE.md

Notes for working on this repo. Keep this file up to date when the
architecture, conventions or workflow change.

## What this is

A PyQt5 GUI for laying out publication figures in physical units. It writes a
JSON layout file. The `plot_layout` package loads that file into a matplotlib
figure (`fl = pl.load_layout(path)` returns a `FigureLayout`). See README.md
for what users see.

## Entry points

- GUI: `plot-layout [layout.json]` (a console script from pyproject.toml) or
  `python -m plot_layout [layout.json]`. Both call `plot_layout.gui.app:main`,
  which parses arguments with argparse and passes unknown options to Qt. A path
  that doesn't exist yet becomes the save target for a new layout.
- Render with empty axes: `python -m plot_layout.mpl layout.json out.pdf`.

## Layout of the code

- `plot_layout/model.py`: the dataclass model (`Layout`, `Style`, item classes)
  and JSON (de)serialization. **No Qt, no matplotlib.**
- `plot_layout/units.py`: unit conversion.
- `plot_layout/mpl.py`: the loader (`load_layout`, `build_figure`,
  `FigureLayout`, `colorbar`, `style_rcparams`, `render_skeleton`) and PDF
  compositing with pymupdf. **Never import Qt here.** Users run it in scripts,
  notebooks and on clusters.
- `plot_layout/template.py`: `make_template()` writes the starter plotting
  script (from the GUI's File menu and the Help dialog, or with
  `python -m plot_layout.template`). With `notebook=True`, used by *Copy
  Python template (Jupyter)*, it uses the layout's absolute path instead of
  `__file__`. It has no Qt and no matplotlib. Update it
  when you add item types or loader features, because it is how users learn
  the API. tests/test_mpl.py runs the generated script with every example line
  uncommented.
- `plot_layout/presets/`: journal presets as JSON plus their loader.
- `plot_layout/gui/`:
  - `qt.py`: binding shim (qtpy if installed, else PyQt5). Always import Qt from here.
  - `document.py`: `Document` holds the `Layout`. All edits go through
    `Document.edit(text, fn, merge_key)`, which snapshots `to_dict()`
    before and after for undo. Undo replaces `doc.layout` with a new object,
    so never hold references to model objects across edits. Look items up by
    `id` instead.
  - `render.py`: the fast QPainter preview. It mirrors matplotlib's rules: fonts
    found via `font_manager.findfont`, ticks from matplotlib's locators, and
    tick-label, axis-label, title and text alignment (including the "lp" minimum
    ascent/descent). It builds a `DisplayList` per item, which is replayed on paint.
  - `canvas.py`: the QGraphicsScene (in mm, y down; model y = H - scene y),
    item drag/resize, snap guides and grid, and the view (zoom, nudge, delete,
    file drops).
  - `snap.py`: the drag and snap geometry, with no Qt and in model
    coordinates. `drag_geometry()` computes the new box. `Snapper` holds the
    targets for one drag. `SnapSettings` is persisted by the main window in
    QSettings (an INI file in `~/.config/plot_layout/`), not in the layout.
  - `fields.py`: the `Form` helper. Each widget commits through `doc.edit`,
    and `refresh()` re-reads the model with signals blocked.
  - `tabs.py`: the figure tab and one form per item type.
  - `main_window.py`: wiring, tabs kept in sync with `layout.items` order,
    menus, file insert and drops (`add_media_files`, with the type detected by
    `media.detect_kind` from the contents), and the matplotlib render dialog.
  - `media.py`: reading and caching image/PDF content. Items store their
    physical source size in `native_w`/`native_h` (the PDF page box, or
    pixels / DPI; None when unknown). Keep them up to date when the file or
    page changes.

## Conventions

- Lengths are stored in mm, and font sizes and line widths in points. The
  display unit is only for showing values. Length fields carry
  `metadata={'length': True}` (use the `length()` helper), so files written in
  other units are converted on load.
- Positions follow matplotlib: origin at the bottom left, and an axes box is the
  spine rectangle.
- Item order = drawing order = panel-label lettering order.
- Item names must be unique. They are the keys of `fl.axes` and are used by
  `sharex`/`sharey` and by `ColorbarItem.source`. Rename through
  `Layout.rename` so references are updated. `Layout._replace_refs` is the one
  place that lists those references, and it is used by both rename and
  remove.
- Dependencies: users are mostly on conda. The core needs only matplotlib,
  numpy and pillow. Keep PyQt5 and pymupdf as optional extras, and don't add
  dependencies that aren't available on conda. The README's "Conda users"
  section documents `pip install --no-deps -e .`.
- File format changes: bump `FORMAT_VERSION` only for incompatible changes.
  New optional fields with defaults are fine, because unknown keys and types
  are ignored on load.

## Testing

```bash
python -m pytest -q        # model, loader, PDF compositing and offscreen GUI tests
```

- The GUI tests run with `QT_QPA_PLATFORM=offscreen` (set in tests/conftest.py).
  In Qt5, `QTest.mouseMove` does not carry button state, so use the `drag()`
  helper in tests/test_gui.py.
- PyQt5 aborts the process on an exception inside a slot. The app (`gui/app.py`
  `install_excepthook`) instead prints the traceback and shows a dialog. Tests
  keep the default, so errors fail loudly.
- `QAction.triggered` passes `checked`. `MainWindow._action` gives it only to
  checkable actions, so a slot with an optional first argument (like
  `export_template(path=None)`) doesn't receive `False`. Test new actions with
  `action.trigger()`, not by calling the method directly.
- Never block the QTabBar's signals while moving tabs. QTabWidget needs
  `tabMoved` to keep its pages in order. Use the `_moving_tabs` guard instead.
- Screenshots: `QT_QPA_PLATFORM=offscreen` plus `window.grab().save(...)`.
  Redirect QSettings first (`QSettings.setPath(IniFormat, UserScope, tmp)`),
  as tests/conftest.py does, so the user's preferences are left untouched.
- Signals emitted while the window is being destroyed (e.g. by the undo stack)
  can reach slots after the C++ objects are gone. Connect them to methods that
  catch `RuntimeError`, not to lambdas.
- Drag and drop tests: use the `drop_files()` helper in tests/test_gui.py.
- PDF rasters: MuPDF pixmaps have premultiplied alpha. `mpl.render_pdf_page`
  un-premultiplies them, because matplotlib and the preview's
  `QImage.Format_RGBA8888` expect straight alpha.
- Fonts: always resolve them with `mpl.resolve_font_files(style)`. A bare string
  passed as `FontProperties(family='sans-serif')` is parsed as a fontconfig
  pattern and fails. The preview then falls back silently to Qt's default
  font.

## Planned / not yet done

- Align/distribute helpers and making a grid of axes. The model stores
  absolute positions, so these helpers should just set them. Snapping already
  exists (gui/snap.py).
- Importing data inside the app.
- The preview only approximates mathtext (it substitutes Unicode). Use the
  render dialog for exact output.
