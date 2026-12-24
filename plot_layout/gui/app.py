"""GUI entry point: ``plot-layout [layout.json]`` or ``python -m plot_layout``."""

import argparse
import os
import sys


def parse_args(argv=None):
    from .. import __version__
    p = argparse.ArgumentParser(
        prog='plot-layout',
        description='Lay out publication figures in physical units. '
                    'In Python: fl = plot_layout.load_layout("layout.json").')
    p.add_argument('layout', nargs='?', help='layout file (.json) to open; created on first save if missing')
    p.add_argument('--version', action='version', version=f'plot_layout {__version__}')
    # Qt's own options (e.g. -style) are passed through to QApplication.
    return p.parse_known_args(argv)


def install_excepthook():
    """Report unexpected errors in a dialog instead of aborting.

    PyQt5 aborts the process when a slot raises and sys.excepthook is the
    default, which loses unsaved work.  Only the application does this; tests
    keep the default so that errors fail loudly.
    """
    import traceback
    busy = []

    def hook(etype, value, tb):
        traceback.print_exception(etype, value, tb)
        if busy:          # an error while showing the dialog
            return
        busy.append(True)
        try:
            from .qt import QtWidgets
            if QtWidgets.QApplication.instance() is not None:
                QtWidgets.QMessageBox.critical(
                    None, 'plot_layout: unexpected error',
                    f'{etype.__name__}: {value}\n\nThe details are printed in the terminal. '
                    'The layout is still open; saving it now is a good idea.')
        except Exception:
            pass
        finally:
            busy.clear()

    sys.excepthook = hook


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    args, qt_args = parse_args(argv)

    from .qt import QtWidgets, Qt
    app = QtWidgets.QApplication.instance()
    if app is None:
        for attr in ('AA_EnableHighDpiScaling', 'AA_UseHighDpiPixmaps'):   # Qt5 only
            if hasattr(Qt, attr):
                QtWidgets.QApplication.setAttribute(getattr(Qt, attr), True)
        app = QtWidgets.QApplication([sys.argv[0]] + qt_args)
    app.setApplicationName('plot_layout')
    install_excepthook()

    from .main_window import MainWindow
    path = args.layout
    if path and not os.path.exists(path):
        # A new file: start empty and remember the name for the first save.
        win = MainWindow()
        win.doc.path = os.path.abspath(path)
        win.on_doc_changed()
    else:
        win = MainWindow(path)
    win.show()
    return app.exec_()


if __name__ == '__main__':
    sys.exit(main())
