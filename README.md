# plot_layout

A GUI tool to lay out the parts of a matplotlib figure in physical units
(mm, cm, in or pt), plus a small Python module that turns the layout into a
matplotlib figure you can draw on.

- Positions and sizes are physical lengths, measured from the **bottom left**
  like matplotlib. An axes rectangle is the data area (the spines), exactly as
  passed to `fig.add_axes`. Tick and axis labels hang outside it, which is what
  you want when lining up panels with shared axes.
- Font sizes and line widths are in points.
- Journal presets for Nature, Science, PNAS and APS. They are starting points, so
  check the journal's current guidelines (each preset's notes say how well its
  numbers are verified). You can add your own presets.
- Item types: axes, colorbars (positioned independently of their axes), text,
  raster images, **PDF pages** (inserted as vector graphics when you save a PDF),
  **shapes** (block arrows, boxes, circles and stars) and straight **lines**.
- `*italic*` and `**bold**` in text items and panel labels.
- Optional LaTeX typesetting (matplotlib's `usetex`), for amsmath, packages and
  anything else mathtext can't do.
- Automatic panel labels (a, b, … / A, B, … / (a), …), lettered in tab order.
- Undo/redo, and a fast preview that uses the same fonts and tick rules as
  matplotlib. *Render with matplotlib* (Ctrl+R) shows the exact result.
- A starter Python script for every layout, with commented-out examples for
  each item. Save it as a file or copy it into a Jupyter notebook.

## Install

```bash
pip install -e ".[all]"      # matplotlib + PyQt5 + pymupdf
# or: pip install -e .        # only the loader (no GUI, no PDF items)
```

### Conda users

plot_layout itself is pure Python. pip skips any dependency that conda has
already installed (conda writes the metadata pip reads), so running
`pip install -e ".[all]"` in a conda environment that already has
matplotlib, PyQt5 and pymupdf adds only plot_layout itself.

If a dependency is *missing*, though, pip fetches it from PyPI. For PyQt5
that brings a second copy of Qt alongside conda's, which is a common cause of
broken environments. On PyPI, recent pymupdf also pulls in heavy extras
(`pymupdf4llm`, `onnxruntime`). To be safe, install the dependencies with
conda first and tell pip to leave dependencies alone:

```bash
conda install matplotlib pillow pyqt
conda install -c conda-forge pymupdf      # optional: only needed for PDF items
pip install --no-deps -e .
```

To see what pip would change without installing anything, run
`pip install --dry-run -e ".[all]"`.

## Use the GUI

```bash
python -m plot_layout [layout.json]      # or: plot-layout [layout.json]
```

Shortcuts below say Ctrl; on a Mac, use ⌘.

- Choose the display unit (mm, cm, in, pt) in the toolbar or the Figure tab.
  Lengths are always stored in mm, so changing it only changes how they are
  shown and entered.
- Insert items with the toolbar or Ctrl+1–6: axes, colorbar, text, image, arrow,
  lines. Boxes, circles and stars are in the *Insert* menu and in the menu of
  the toolbar's *Add Arrow* button.
  Ctrl+D duplicates the selected item.
  *Add Image…* accepts raster images and PDFs and tells them apart by their
  contents. You can also **drag files onto the preview**: each one is placed
  with its top-left corner where you drop it. Dropping a `.json` layout opens it.
  You can also drop a PDF or image dragged from another app, such as an
  equation from LaTeXiT, or paste one with Ctrl+V (*Edit → Paste image or
  PDF*). It is embedded in the layout.
- Images and PDFs come in at their **actual size**: the page size for a PDF,
  or pixels ÷ DPI for an image that records its DPI (matplotlib's PNGs do).
  Anything larger than the page is scaled down to fit, and the status bar says
  so. *Set to original size* in the item's tab restores the actual size,
  keeping the top-left corner. An image without DPI information comes in
  40 mm wide.
- Images and PDFs are embedded in the layout file by default, so the layout
  stands on its own. Untick *Embed in layout* to store only a link (a path
  relative to the layout); *Reload* re-reads a changed file.
- Drag to move. Drag edges or corners to resize. Shift+drag constrains the move
  to one direction. Arrow keys nudge (hold Shift for bigger steps), and Del
  deletes.
- **Shapes** are defined by two points, which you drag in the preview:
  - an arrow goes from its start to its tip;
  - a box has the points at opposite corners;
  - a circle or star has them at the ends of a diameter, and a star points at
    the second one.

  Drag the body to move the whole shape. Shift while dragging a point keeps
  the direction to steps of 45°, so a box becomes a square. The *Type*
  dropdown in the shape's tab switches between arrow, box, circle and star,
  keeping the points. Untick *Fill* for an outline only. Arrows also have a
  shaft width, head size and an optional second head, and stars a number of
  points.
- **Lines**: one lines item holds any number of straight lines with the same
  colour, width and style (solid, dashed, dotted, dash-dot). Add and remove
  lines, or type their coordinates, in its tab. Drag an end in the preview to
  move it, or a line to move them all. For lines in another style, add
  another lines item.
- **Text** items and panel labels understand `*italic*`, `**bold**` and
  `***bold italic***`, which can be mixed with mathtext (`$...$`). Write `\*`
  for a literal star. A star that can't start or end emphasis, as in
  `p < 0.05 *`, stays a star.
- **LaTeX** (*Use LaTeX* in the figure tab's Fonts section) typesets all text
  with LaTeX, through matplotlib's `text.usetex`. It needs a LaTeX
  installation with `dvipng` on the `PATH` of the program you run.
  - Matplotlib's own mathtext already covers a lot (`\vec`, `\hat`, `\frac`,
    Greek, `\mathbf`…). Turn on LaTeX for what it lacks: `pmatrix`,
    `\boldsymbol`, `\text`, `align`, `siunitx` and other packages.
  - Text must then be valid LaTeX, e.g. `50\%`, `\&`, `\#`.
  - The *LaTeX preamble* box (default `\usepackage{amsmath}`) loads packages.
  - LaTeX uses the first font in *Preferred fonts* that it knows (Helvetica,
    Times, Palatino, Charter, …), or Computer Modern. The *Resolved font* line
    shows which one.
  - Math, including the tick labels, uses the LaTeX math font (Computer
    Modern) unless you change it: for sans-serif math in Helvetica, add
    `\usepackage[helvet]{sfmath}` to the preamble.
  - `*italic*`/`**bold**` still work: each styled piece is typeset on its own
    and placed after the previous one. Bold panel labels and text items are
    wrapped in `\textbf{…}`, because LaTeX ignores matplotlib's font weight.
  - The preview approximates LaTeX. The render window (Ctrl+R) shows the real
    thing, and LaTeX errors appear at its bottom.
- **Equations with colour, or anything else LaTeX can do**: typeset them
  with LaTeX and insert the PDF. *Help → LaTeX for equations…* gives the
  preamble and font size that match the figure's text and math, for LaTeXiT
  or as a standalone `.tex` file (also `python -m plot_layout.latex
  layout.json equation.tex`). Drop or paste the PDF: it comes in at its actual size, so its font
  size matches. Don't scale it (*Set to original size* undoes a resize). LaTeX can't use Arial, so the template uses
  Helvetica, which looks almost the same.
- Colours (shapes, lines, text) have a swatch that opens a colour picker. You
  can also type any matplotlib colour: a name, `#1f77b4`, a grey level such as
  `0.5`, `C0`…`C9`, or `none`.
- Shapes, lines and text are always drawn above axes, images and PDFs, as in
  matplotlib, where they belong to the figure rather than to an axes. Text is
  drawn above shapes and lines. Otherwise, the tab order is the drawing
  order.
- **Snapping** (the *Snap* toolbar button, or *View → Snapping*): while you
  drag, items snap to:
  - the edges and centres of other items and of the page;
  - the width or height of another item, when resizing;
  - an optional grid (*Show grid*, *Grid spacing…*).

  Magenta guides show what an item snapped to, and holding Alt (Option on a
  Mac) suspends snapping. These settings are editor preferences, saved in
  `~/.config/plot_layout/plot_layout.ini` rather than in the layout.
- Each item has its own tab. Drag tabs to reorder items, which changes the
  panel lettering and the drawing order (see above).
- Ctrl+wheel zooms, Ctrl+0 fits the page to the window, and Ctrl+9 shows the
  page at roughly actual size.
- The dashed outline around each axes shows how far its labels reach.
- *File → Export skeleton…* renders the layout through matplotlib with empty
  axes (PDF, PNG or SVG), which is handy for checking alignment or sending a
  draft.
- If a command fails unexpectedly, a dialog shows the error and the window
  stays open, so you can save your work. The full traceback is printed in the
  terminal.

## Use the layout in Python

```python
import plot_layout as pl

fl = pl.load_layout('figure1.json')   # also sets matplotlib rcParams from the layout
fl['ax1'].plot(x, y)                  # fl.axes is a {name: Axes} dict; fl.fig is the Figure
im = fl['ax2'].imshow(data, aspect='auto')
fl.colorbar('cbar1')                  # if cbar1 is linked to ax2 in the layout, or:
fl.colorbar(im, 'cbar1')              # orientation, tick side and label come from the layout
fl.savefig('figure1.pdf')
```

### Starter code

The easiest way to start is the generated template. It loads the layout and
has a section for every item, with commented-out examples: plotting, images,
colorbars, labels and saving. It runs as is, and you uncomment what you need.

- **Script:** *File → Export Python template…* writes e.g. `figure1_plot.py`,
  which finds the layout relative to its own location.
- **Jupyter:** *File → Copy Python template (Jupyter)* (Ctrl+Shift+C) copies
  code for a notebook cell. Notebooks have no `__file__`, so this version uses
  the layout's absolute path. Save the layout before running the cell, because
  the code reads the saved file.
- *Help → Using the layout in Python* shows the template, with a *For Jupyter*
  switch, a *Copy* button and a *Save as script…* button.
- **Command line:** `python -m plot_layout.template figure1.json` writes
  `figure1_plot.py`. Add `-o -` to print the template instead, and
  `--notebook` for the Jupyter version.

### Colorbars

- In the layout, a colorbar is only a box. It takes no space from any axes,
  which is what lets you place it exactly.
- To link it to an axes, set *Colour scale from* in the colorbar's tab.
  `fl.colorbar('cbar1')` then uses the image or mesh drawn last in that axes
  (`imshow`, `pcolormesh`, `contourf`, `scatter(c=...)`). Contour lines drawn
  on top are skipped. Draw the image before the colorbar. The tab's *Match
  height of …* button gives the colorbar the same height as the axes (the same
  width, for a horizontal bar).
- Without a link, pass the mappable: `fl.colorbar(im, 'cbar1')`.
- Keyword arguments go to matplotlib (`ticks=`, `extend=`, `format=`, …), and
  the result is an ordinary `Colorbar`.
- Use `imshow(..., aspect='auto')`. The default (`'equal'`) shrinks the axes
  inside its box to make square pixels, so it no longer lines up with the
  layout. For square pixels, give the axes the right proportions in the layout.

### Notes

- **Always save with `fl.savefig`.** With PDF items, it inserts the vector PDF
  pages into the matplotlib output (this needs `pymupdf`). They are stacked as
  on screen: other axes below the PDF pages, and shapes, lines, text, panel labels and
  anything you draw into a PDF item's own axes (e.g. `fl['pdf1'].annotate(…)`)
  above them. On screen and in raster formats, PDF items are drawn as raster
  images.
- Don't use `bbox_inches='tight'`, because it changes the figure size. Jupyter's
  inline backend crops figures *for display only*, so the saved file still has
  the size from the layout.
- `load_layout` creates the figure with pyplot, so it shows up in Jupyter like
  any other figure. Pass `fig=` to use a figure of your own. Edits saved in the
  GUI take effect the next time the cell runs.
- `pl.style_context(path)` applies the style only temporarily, and
  `pl.apply_style(path)` applies it without building a figure.
- `python -m plot_layout.mpl layout.json out.pdf` renders the layout with empty
  axes.
- Text items are in `fl.texts` (a `{name: Text}` dict), and
  `fl.panel_label(name)` returns an item's panel label. Shapes are in
  `fl.shapes` (matplotlib patches, e.g. `fl.shapes['arrow1'].set_facecolor('C0')`),
  and lines items in `fl.lines` (one `LineCollection` each).
- `fl.text(x, y, '*(a)* **note**')` adds text at a position in mm from the
  bottom left, with the same `*italic*`/`**bold**` markup. To use the markup
  elsewhere, `pl.RichText` is a drop-in `matplotlib.text.Text`.

## File format

The layout is a plain JSON file with lengths in mm (`"length_unit": "mm"`;
`cm`, `in` and `pt` are also accepted when reading hand-written files).
Embedded images and PDFs are stored as base64 strings. Linked files are stored
as paths relative to the layout file.

```json
{
  "format": "plot_layout", "version": 1, "length_unit": "mm",
  "figure": {"width": 89, "height": 45, "display_unit": "mm", "preset": "Nature",
             "style": {"font_size": 7, "tick_label_size": 6, "...": "..."}},
  "items": [
    {"type": "axes", "id": "…", "name": "trace", "x": 11, "y": 8, "w": 30, "h": 32,
     "xlabel": "Time (s)", "panel_label": true, "...": "..."}
  ]
}
```

## Custom presets

Put JSON files in `~/.config/plot_layout/presets/` (or in the directory named
by `$PLOT_LAYOUT_PRESETS`). See [plot_layout/presets/nature.json](plot_layout/presets/nature.json)
for the format.

## Examples

See [examples/](examples/): `make_example_layout.py` builds a layout in code,
and `plot_example.py` draws on it.
