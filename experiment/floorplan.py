"""Convert simulation grids to compact, exact SVG shapes for the results viewer."""

from . import ROOT


def _rectangles(mask):
    """Combine equal horizontal runs on consecutive rows without filling any gaps."""
    import numpy as np

    edges = np.diff(np.pad(mask, ((0, 0), (1, 1))).astype(np.int8), axis=1)
    rectangles = []
    active = {}
    for y, row in enumerate(edges):
        for left, right in np.flatnonzero(row).reshape(-1, 2).tolist():
            span = (left, right)
            rect = active.get(span)
            if rect and rect[1] + rect[3] == y:
                rect[3] += 1
            else:
                active[span] = [left, y, right - left, 1]
                rectangles.append(active[span])
    return rectangles


def _path(rectangles):
    return "".join(f"M{x} {y}h{w}v{h}h{-w}z" for x, y, w, h in rectangles)


def geometry(floor, zones, names):
    """Label the full stacked zone grid first. Door openings come from the floor grid."""
    import numpy as np
    from scipy import ndimage

    if floor.ndim != 2 or floor.shape != zones.shape or not np.array_equal(floor == 2, zones == 2):
        return None
    labels, count = ndimage.label(zones == 0, structure=ndimage.generate_binary_structure(2, 1))
    if not count or set(names) != {f"room_{i}" for i in range(1, count + 1)}:
        return None
    # The floor generator stacks floors with all-exterior separator rows.
    bands, _ = ndimage.label((floor != 2).any(axis=1))
    floors = []
    for (span,) in ndimage.find_objects(bands):
        cols = np.flatnonzero((floor[span] != 2).any(axis=0))
        box = (span, slice(cols[0], cols[-1] + 1))
        grid = labels[box]
        rooms = []
        for index in np.unique(grid[grid > 0]).tolist():
            rectangles = _rectangles(grid == index)
            # Keep the two-line label inside a solid part of irregular rooms.
            x, y, w, h = max(rectangles, key=lambda r: min(r[2], r[3] * 1.35))
            rooms.append(dict(name=f"room_{index}", path=_path(rectangles),
                              x=x+w/2, y=y+h/2, size=min(10, w/3.1, h/2.25)))
        if not rooms:
            return None
        floors.append(dict(width=grid.shape[1], height=grid.shape[0],
                           walls=_path(_rectangles(floor[box] == 1)), rooms=rooms))
    return floors


def load_plan(folder, names, root=ROOT / "scenarios"):
    """Keep the timeline available when a historical scenario has no matching map."""
    case = root / folder.parent.parent.name / folder.parent.name
    try:
        if not case.resolve().is_relative_to(root.resolve()):
            return None
        paths = [case / file for file in ("floor_plan.npy", "zone_map.npy")]
        if not all(p.is_file() and p.resolve().is_relative_to(root.resolve()) for p in paths):
            return None
        import numpy as np

        return geometry(*(np.load(p, allow_pickle=False) for p in paths), names)
    except (OSError, ValueError, ImportError, EOFError):
        return None
