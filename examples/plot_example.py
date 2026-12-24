"""Draw on the example layout and save it."""
import numpy as np
import plot_layout as pl

fl = pl.load_layout('example_layout.json')

t = np.linspace(0, 10, 500)
fl['trace'].plot(t, np.sin(t) * np.exp(-t / 5))

x = np.linspace(-1, 1, 200)
im = fl['image'].imshow(np.exp(-(x[:, None] ** 2 + x ** 2) * 3), extent=(0, 10, -1, 1),
                        aspect='auto', origin='lower')
fl.colorbar('cbar')          # linked to 'image' in the layout; or fl.colorbar(im, 'cbar')

fl.savefig('example.pdf')
fl.savefig('example.png')
print('wrote example.pdf and example.png')
