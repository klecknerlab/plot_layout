import os
import sys

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('MPLBACKEND', 'Agg')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture
def small_pdf(tmp_path):
    """A small vector PDF made with matplotlib."""
    from matplotlib.figure import Figure
    fig = Figure(figsize=(2, 1))
    ax = fig.add_axes([0.2, 0.25, 0.7, 0.45])
    ax.plot([0, 1], [0, 1])
    ax.set_title('INSERTED')
    path = tmp_path / 'part.pdf'
    fig.savefig(path)
    return path


@pytest.fixture
def small_png(tmp_path):
    import numpy as np
    from PIL import Image
    arr = (np.random.default_rng(0).random((20, 40, 3)) * 255).astype('uint8')
    path = tmp_path / 'img.png'
    Image.fromarray(arr).save(path)
    return path


@pytest.fixture(autouse=True, scope='session')
def isolated_qt_settings(tmp_path_factory):
    """Keep GUI tests from reading/writing the user's real preferences."""
    try:
        from PyQt5.QtCore import QSettings
    except ImportError:
        return
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope,
                      str(tmp_path_factory.mktemp('qsettings')))
