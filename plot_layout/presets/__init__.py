"""Journal presets.

Built-in presets live in this package as JSON files.  Users can add their own
by placing JSON files in ``~/.config/plot_layout/presets`` (or the directory
named by the ``PLOT_LAYOUT_PRESETS`` environment variable).

A preset file looks like::

    {
      "name": "My journal",
      "notes": "free text shown in the GUI",
      "widths": {"single column": 85, "double column": 175},   # mm
      "default_width": "single column",
      "max_height": 220,                                         # mm, optional
      "style": {"font_size": 7, ...}                             # any Style fields
    }
"""

import json
import os
from pathlib import Path

BUILTIN_DIR = Path(__file__).parent


def user_dir():
    env = os.environ.get('PLOT_LAYOUT_PRESETS')
    if env:
        return Path(env)
    return Path.home() / '.config' / 'plot_layout' / 'presets'


def load_presets():
    """Return a dict ``{name: preset_dict}``; user presets override built-ins."""
    presets = {}
    for d in (BUILTIN_DIR, user_dir()):
        if not d.is_dir():
            continue
        for fn in sorted(d.glob('*.json')):
            try:
                with open(fn, encoding='utf-8') as f:
                    p = json.load(f)
            except (OSError, ValueError):
                continue
            if 'name' in p:
                presets[p['name']] = p
    return presets


def apply_preset(layout, preset, width_name=None):
    """Apply ``preset`` (a dict) to ``layout`` in place."""
    from ..model import Style
    valid = {f for f in Style.__dataclass_fields__}
    for k, v in preset.get('style', {}).items():
        if k in valid:
            setattr(layout.style, k, v)
    widths = preset.get('widths', {})
    if width_name is None:
        width_name = preset.get('default_width')
    if width_name in widths:
        layout.width = float(widths[width_name])
    max_h = preset.get('max_height')
    if max_h and layout.height > max_h:
        layout.height = float(max_h)
    layout.preset = preset.get('name', '')
