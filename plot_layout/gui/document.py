"""The edited document: a Layout plus snapshot-based undo/redo."""

import os
import time

from .qt import QtCore, QtWidgets, Signal
from ..model import Layout, ImageItem

MERGE_WINDOW = 2.0   # seconds; consecutive edits of one field merge into one undo step


class SnapshotCommand(QtWidgets.QUndoCommand):
    def __init__(self, doc, text, before, after, merge_key):
        super().__init__(text)
        self.doc = doc
        self.before = before
        self.after = after
        self.merge_key = merge_key
        self.time = time.monotonic()
        self._skip_redo = True   # the change is already applied when pushed

    def id(self):
        return 1 if self.merge_key else -1

    def mergeWith(self, other):
        if other.merge_key != self.merge_key or other.time - self.time > MERGE_WINDOW:
            return False
        self.after = other.after
        self.time = other.time
        return True

    def redo(self):
        if self._skip_redo:
            self._skip_redo = False
            return
        self.doc._restore(self.after)

    def undo(self):
        self.doc._restore(self.before)


class Document(QtCore.QObject):
    #: Emitted after any change of the layout (edit, undo, redo, load).
    changed = Signal()
    #: A short message for the status bar.
    message = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout = Layout()
        self.path = None
        self.undo_stack = QtWidgets.QUndoStack(self)

    # -- editing ------------------------------------------------------------
    def edit(self, text, fn, merge_key=None):
        """Apply ``fn(layout)`` as one undoable step.  Returns True if anything changed."""
        before = self.layout.to_dict()
        try:
            fn(self.layout)
        except Exception:
            self.layout = Layout.from_dict(before)
            raise
        after = self.layout.to_dict()
        if after == before:
            self.changed.emit()   # let widgets revert rejected input
            return False
        self.undo_stack.push(SnapshotCommand(self, text, before, after, merge_key))
        self.changed.emit()
        return True

    def _restore(self, snapshot):
        self.layout = Layout.from_dict(snapshot)
        self.changed.emit()

    # -- files --------------------------------------------------------------
    @property
    def base_dir(self):
        return os.path.dirname(os.path.abspath(self.path)) if self.path else os.getcwd()

    def new(self, layout=None):
        self.layout = layout or Layout()
        self.path = None
        self.undo_stack.clear()
        self.changed.emit()

    def open(self, path):
        layout = Layout.load(path)
        self.layout = layout
        self.path = path
        self.undo_stack.clear()
        self.changed.emit()

    def save(self, path=None):
        path = path or self.path
        new_dir = os.path.dirname(os.path.abspath(path))
        old_dir = self.base_dir
        # Keep image/PDF paths relative to the layout file.
        for item in self.layout.items:
            if isinstance(item, ImageItem) and item.path:
                abs_path = item.path if os.path.isabs(item.path) else os.path.join(old_dir, item.path)
                try:
                    item.path = os.path.relpath(abs_path, new_dir)
                except ValueError:   # e.g. different drive on Windows
                    item.path = abs_path
        self.layout.save(path)
        self.path = path
        self.undo_stack.setClean()
        self.changed.emit()

    def abs_path(self, path):
        if not path:
            return ''
        return path if os.path.isabs(path) else os.path.normpath(os.path.join(self.base_dir, path))
