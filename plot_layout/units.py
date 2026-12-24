"""Physical unit conversions.

All lengths in the layout model are stored in millimetres.  Font sizes and
line widths are always in typographic points (1 pt = 1/72 in), matching
matplotlib.
"""

MM_PER_UNIT = {
    'mm': 1.0,
    'cm': 10.0,
    'in': 25.4,
    'pt': 25.4 / 72.0,
}

#: Units offered to the user for lengths/positions.
DISPLAY_UNITS = ('mm', 'cm', 'in', 'pt')

#: Millimetres per typographic point.
PT = 25.4 / 72.0


def to_mm(value, unit):
    """Convert ``value`` in ``unit`` to millimetres."""
    return value * MM_PER_UNIT[unit]


def from_mm(value, unit):
    """Convert ``value`` in millimetres to ``unit``."""
    return value / MM_PER_UNIT[unit]


def convert(value, from_unit, to_unit):
    return value * MM_PER_UNIT[from_unit] / MM_PER_UNIT[to_unit]
