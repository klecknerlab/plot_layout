"""Read PDF data from the macOS pasteboards, which Qt 5 can't see.

Apps such as LaTeXiT drag (and copy) an equation as PDF data
(``com.adobe.pdf``) plus a promised file.  Qt 5 converts neither into
QMimeData, so the drop looks empty.  This module reads the drag or general
pasteboard directly through the Objective-C runtime (ctypes, so PyObjC is not
needed).

Only use it with Qt's ``cocoa`` platform (see :func:`active`).  Every function
returns None/False elsewhere or if anything goes wrong.
"""

import ctypes
import ctypes.util
import sys

DRAG = 'Apple CFPasteboard drag'
GENERAL = 'Apple CFPasteboard general'
PDF_TYPES = ('com.adobe.pdf', 'Apple PDF pasteboard type')

_rt = None


class _Runtime:
    def __init__(self):
        self.objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library('objc'))
        ctypes.cdll.LoadLibrary('/System/Library/Frameworks/AppKit.framework/AppKit')
        self.objc.objc_getClass.restype = ctypes.c_void_p
        self.objc.objc_getClass.argtypes = [ctypes.c_char_p]
        self.objc.sel_registerName.restype = ctypes.c_void_p
        self.objc.sel_registerName.argtypes = [ctypes.c_char_p]
        self._fns = {}

    def send(self, obj, sel, *args, restype=ctypes.c_void_p, argtypes=()):
        """``[obj sel args...]``; objc_msgSend cast to the exact prototype."""
        key = (restype, tuple(argtypes))
        if key not in self._fns:
            proto = ctypes.CFUNCTYPE(restype, ctypes.c_void_p, ctypes.c_void_p, *argtypes)
            self._fns[key] = proto(('objc_msgSend', self.objc))
        return self._fns[key](obj, self.objc.sel_registerName(sel.encode()), *args)

    def cls(self, name):
        return self.objc.objc_getClass(name.encode())

    def nsstring(self, s):
        return self.send(self.cls('NSString'), 'stringWithUTF8String:', s.encode(),
                         argtypes=(ctypes.c_char_p,))

    def pasteboard(self, name):
        return self.send(self.cls('NSPasteboard'), 'pasteboardWithName:', self.nsstring(name),
                         argtypes=(ctypes.c_void_p,))

    def data(self, pb, uti):
        d = self.send(pb, 'dataForType:', self.nsstring(uti), argtypes=(ctypes.c_void_p,))
        if not d:
            return None
        n = self.send(d, 'length', restype=ctypes.c_ulong)
        ptr = self.send(d, 'bytes')
        return ctypes.string_at(ptr, n) if n and ptr else None

    def types(self, pb):
        arr = self.send(pb, 'types')
        if not arr:
            return []
        out = []
        for i in range(self.send(arr, 'count', restype=ctypes.c_ulong)):
            s = self.send(arr, 'objectAtIndex:', i, argtypes=(ctypes.c_ulong,))
            out.append(ctypes.string_at(self.send(s, 'UTF8String')).decode())
        return out


def _runtime():
    global _rt
    if _rt is None:
        if sys.platform != 'darwin':
            _rt = False
        else:
            try:
                _rt = _Runtime()
            except Exception:
                _rt = False
    return _rt or None


def active():
    """True when Qt uses the real macOS pasteboards (not e.g. offscreen tests)."""
    if sys.platform != 'darwin':
        return False
    from .qt import QtGui
    return QtGui.QGuiApplication.platformName() == 'cocoa'


def types(name=DRAG):
    """The pasteboard's types (for diagnostics)."""
    rt = _runtime()
    if rt is None:
        return []
    try:
        return rt.types(rt.pasteboard(name))
    except Exception:
        return []


def has_pdf(name=DRAG):
    return any(t in PDF_TYPES for t in types(name))


def pdf_data(name=DRAG):
    """The PDF on the pasteboard ``name`` as bytes, or None."""
    rt = _runtime()
    if rt is None:
        return None
    try:
        pb = rt.pasteboard(name)
        for uti in PDF_TYPES:
            data = rt.data(pb, uti)
            if data and data.startswith(b'%PDF'):
                return data
    except Exception:
        pass
    return None
