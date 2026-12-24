"""Loading and caching of image / PDF content for the preview."""

import base64
import io
import os

from .qt import QtGui
from ..model import PdfItem
from .. import mpl as plmpl
from ..units import MM_PER_UNIT, PT

MM_PER_INCH = MM_PER_UNIT['in']

PDF_PREVIEW_DPI = 200


#: File dialog filter for "Add image" (raster images and PDFs).
MEDIA_FILTER = ('Images and PDFs (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.gif *.webp *.pdf);;'
                'All files (*)')


def detect_kind(path):
    """Return 'pdf', 'image' or None, judged from the file contents (not the name)."""
    try:
        with open(path, 'rb') as f:
            head = f.read(1024)
    except OSError:
        return None
    if b'%PDF-' in head:          # the header may follow a few junk bytes
        return 'pdf'
    try:
        from PIL import Image
        with Image.open(path) as img:
            img.verify()
        return 'image'
    except Exception:
        return None


#: Images whose DPI is below this are treated as having no DPI information.
MIN_DPI = 10


def _image_size_mm(img):
    """Physical size of a PIL image from its DPI metadata, or None."""
    dpi = img.info.get('dpi')
    try:
        dx, dy = (float(v) for v in dpi)
    except (TypeError, ValueError):
        return None
    if dx < MIN_DPI or dy < MIN_DPI:
        return None
    # PNG stores whole pixels per metre, so 300 dpi reads back as 299.9994.
    dx, dy = (round(v) if abs(v - round(v)) < 1e-3 * v else v for v in (dx, dy))
    w, h = img.size
    return w / dx * MM_PER_INCH, h / dy * MM_PER_INCH


def pdf_page_geometry(raw, page):
    """Return ``(aspect, page_count, (w_mm, h_mm))`` for a page of a PDF."""
    n, sizes = plmpl.pdf_page_info(raw)
    w, h = sizes[min(max(page, 0), n - 1)]
    return (h / w if w else 1.0), n, (w * PT, h * PT)


def native_size_mm(raw, is_pdf, page=0):
    """Physical size ``(w_mm, h_mm)`` of a PDF page or an image, or None if unknown."""
    if is_pdf:
        return pdf_page_geometry(raw, page)[2]
    from PIL import Image
    with Image.open(io.BytesIO(raw)) as img:
        return _image_size_mm(img)


def read_media_file(path, is_pdf):
    """Read an image or PDF file for an item.

    Returns a dict with ``data`` (base64), ``data_format``, ``aspect``,
    ``page_count`` and ``native`` (the physical size of the first page or of
    the image in mm, or None if the image has no DPI information).  Raises an
    exception if the file cannot be read.
    """
    with open(path, 'rb') as f:
        raw = f.read()
    ext = os.path.splitext(path)[1][1:].lower()
    if is_pdf:
        aspect, n, native = pdf_page_geometry(raw, 0)
        fmt = 'pdf'
    else:
        from PIL import Image
        with Image.open(io.BytesIO(raw)) as img:
            w, h = img.size
            fmt = (img.format or ext).lower()
            native = _image_size_mm(img)
        aspect = h / w if w else 1.0
        n = 1
    return dict(data=base64.b64encode(raw).decode('ascii'), data_format=fmt,
                aspect=aspect, page_count=n, native=native)


def _qimage_from_array(arr):
    h, w = arr.shape[:2]
    n = arr.shape[2] if arr.ndim == 3 else 1
    fmt = {4: QtGui.QImage.Format_RGBA8888, 3: QtGui.QImage.Format_RGB888,
           1: QtGui.QImage.Format_Grayscale8}[n]
    return QtGui.QImage(arr.tobytes(), w, h, w * n, fmt).copy()


class MediaCache:
    """Decoded QImages keyed by content, so undo/redo does not re-decode."""

    MAX_ENTRIES = 64

    def __init__(self):
        self._cache = {}
        self.errors = {}

    def qimage(self, item, base_dir):
        is_pdf = isinstance(item, PdfItem)
        page = int(item.page) if is_pdf else 0
        if item.embed and item.data:
            key = ('data', item.data, page)
        elif item.path:
            path = item.path if os.path.isabs(item.path) else os.path.join(base_dir, item.path)
            try:
                mtime = os.path.getmtime(path)
            except OSError:
                return None
            key = ('file', path, mtime, page)
        else:
            return None
        if key in self._cache:
            return self._cache[key]

        img = None
        raw = plmpl.item_bytes(item, base_dir)
        if raw is not None:
            try:
                if is_pdf:
                    img = _qimage_from_array(plmpl.render_pdf_page(raw, page, PDF_PREVIEW_DPI))
                else:
                    img = QtGui.QImage.fromData(raw)
                    if img.isNull():   # format Qt cannot read: try Pillow
                        import numpy as np
                        from PIL import Image
                        pil = Image.open(io.BytesIO(raw)).convert('RGBA')
                        img = _qimage_from_array(np.asarray(pil))
            except Exception as e:   # missing pymupdf, corrupt file, ...
                self.errors[item.id] = str(e)
                img = None
        if img is not None and img.isNull():
            img = None
        if len(self._cache) >= self.MAX_ENTRIES:
            self._cache.clear()
        self._cache[key] = img
        return img
