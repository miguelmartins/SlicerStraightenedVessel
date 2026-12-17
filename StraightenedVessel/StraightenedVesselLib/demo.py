"""Synthetic, curved vessel trees with a side branch and a second mask for comparison."""

import numpy as np
from scipy import ndimage


def volumes():
    """Return a mask, grayscale image and comparison mask in IJK order, plus voxel size in mm."""
    spacing = 0.45
    mask = np.zeros((190, 110, 228), np.uint8)
    comparison = np.zeros_like(mask)

    def draw(x, y, z, radius, other):
        # Sweep spheres along the curve to keep the cross-section round on steep bends.
        for cx, cy, cz, r, r2 in zip(x, y, z, radius, other):
            center = np.array([cx, cy, cz]) / spacing
            width = max(r, r2) / spacing
            box = tuple(slice(int(c - width), int(c + width) + 1) for c in center)
            distance2 = sum((axis - c) ** 2 for axis, c in zip(np.ogrid[box], center))
            mask[box] |= distance2 <= (r / spacing) ** 2
            comparison[box] |= distance2 <= (r2 / spacing) ** 2

    t = np.linspace(0, 1, 601)
    x = 34 - 20 * np.sin(0.9 * np.pi * t)
    y = 11 + 4 * np.sin(2 * np.pi * t) + 11 * t
    z = 96 - 86 * t
    radius = 2.7 - 1.7 * t
    # The orange mask narrows near the initial position of marker C.
    draw(x, y, z, radius, radius - 0.85 * np.exp(-((t - 0.55) / 0.07) ** 2))
    joint = 165
    branch = 1.6 - 0.8 * t
    draw(x[joint] + 30 * t, y[joint] - 8 * t, z[joint] - 39 * t, branch, branch)
    radius = 2.3 - 1.4 * t
    draw(46 + 26 * np.sin(0.85 * np.pi * t), 36 - 17 * t, 80 - 65 * t, radius, radius)

    image = ndimage.gaussian_filter(mask.astype(np.float32), sigma=0.85)
    return mask, (image * 520 - 90).astype(np.int16), comparison, spacing
