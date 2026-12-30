"""Exact regression checks for the accelerated floor-plan query."""

import unittest
from types import SimpleNamespace

import numpy as np

from experiment.zone_temperatures import _gather_cells, accelerate_zone_means


class ZoneTemperatureTests(unittest.TestCase):
    def test_matches_numpy_with_replaced_and_modified_grid(self):
        rng = np.random.default_rng(100425)
        shape = (127, 130)
        order = rng.permutation(np.prod(shape))
        zones = {str(i): np.unravel_index(indices, shape)
                 for i, indices in enumerate(np.split(order, [1, 8, 137, 1024, 4096]))}
        building = SimpleNamespace(temp=rng.uniform(275., 310., size=shape),
                                   _zone_indices=zones.__getitem__)

        def reference():
            return {key: np.mean(building.temp[index]) for key, index in zones.items()}

        building.get_zone_average_temps = reference
        accelerate_zone_means(building)
        self.assertEqual(building.get_zone_average_temps(), reference())
        self.assertTrue(_gather_cells.nopython_signatures)
        building.temp += rng.standard_normal(shape)
        self.assertEqual(building.get_zone_average_temps(), reference())
        building.temp = np.asfortranarray(rng.uniform(270., 320., size=shape))
        self.assertEqual(list(building.get_zone_average_temps().items()), list(reference().items()))
        building.temp = building.temp.astype(np.float32)
        self.assertEqual(building.get_zone_average_temps(), reference())
