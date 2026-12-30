"""Accelerate the flexible floor plan's repeated zone temperature queries."""

import numpy as np
from numba import njit


@njit(cache=True)
def _gather_cells(temperatures, indices):
    values = np.empty(indices.size, dtype=temperatures.dtype)
    for i in range(indices.size):
        values[i] = temperatures[indices[i]]
    return values


def accelerate_zone_means(building):
    """Cache fixed geometry for this instance, never the changing temperatures."""
    original = building.get_zone_average_temps
    if not hasattr(building, "_zone_indices"):
        return
    zones = tuple(original())
    if not zones:
        return
    shape = building.temp.shape
    cells = [np.ravel_multi_index(building._zone_indices(zone), shape) for zone in zones]
    indices = np.concatenate(cells)
    boundaries = np.cumsum([0] + [len(cell) for cell in cells])
    slices = [slice(a, b) for a, b in zip(boundaries[:-1], boundaries[1:])]

    def get_zone_average_temps():
        # The solver and checkpoint restore both replace the temperature array.
        temp = building.temp
        if temp.shape != shape or temp.dtype != np.float64:
            return original()
        values = _gather_cells(temp.ravel(), indices)
        # Preserve NumPy's original reduction order, including its rounding.
        # The old per-zone minimum and maximum were discarded by this query.
        return {zone: values[part].mean() for zone, part in zip(zones, slices)}

    building.get_zone_average_temps = get_zone_average_temps
