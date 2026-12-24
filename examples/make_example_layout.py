"""Create example_layout.json programmatically (normally you'd use the GUI).

    python make_example_layout.py
    python -m plot_layout example_layout.json     # open it in the GUI
    python plot_example.py                        # draw on it
"""
from plot_layout import Layout, AxesItem, ColorbarItem
from plot_layout.presets import load_presets, apply_preset

L = Layout(height=45)
apply_preset(L, load_presets()['Nature'], 'single column')     # 89 mm wide
L.add(AxesItem(name='trace', x=11, y=8, w=30, h=32, xlabel='Time (s)', ylabel='Signal (mV)',
               xlim=[0, 10]))
L.add(AxesItem(name='image', x=48, y=8, w=25, h=32, xlabel='$x$ (μm)', yticklabels=False,
               sharey='trace'))
L.add(ColorbarItem(name='cbar', x=75, y=8, w=2.5, h=32, label='Intensity', source='image'))
L.save('example_layout.json')
print('wrote example_layout.json')
