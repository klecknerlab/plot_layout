"""Qt binding shim: uses qtpy if installed (PyQt5/6, PySide2/6), else PyQt5."""

try:
    from qtpy import QtCore, QtGui, QtWidgets  # noqa: F401
    from qtpy.QtCore import Signal  # noqa: F401
except ImportError:
    from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: F401
    from PyQt5.QtCore import pyqtSignal as Signal  # noqa: F401

Qt = QtCore.Qt
