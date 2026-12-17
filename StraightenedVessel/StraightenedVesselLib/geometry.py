"""From a vessel mask to straightened vessels, with nothing but the mask. Only numpy and scipy, which
Slicer ships, and no Slicer imports, so it also runs (and is tested) outside Slicer.

Arrays are indexed (i, j, k) like a nibabel array, affines map (i, j, k) to RAS mm, and every point is
in RAS mm.

1. find_trees: the mask's vessel trees, each starting at its ostium.
2. Tree.branches: the paths from the ostium to every tip, the longest first. centerline smooths one.
3. straighten: volumes resampled on planes perpendicular to a centerline, as in a curved MPR.
4. equivalent_radius: the radius of a mask along it.
"""

from dataclasses import dataclass, field

import numpy as np
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree

# Planes across the vessel, as in notebooks/awakening_imagecas.ipynb.
STEP, PIXEL, HALF_WIDTH = 0.5, 0.2, 6.0  # mm: plane spacing, pixel size, half width of each plane
SMOOTHING = 1.0  # mm: Gaussian sigma along the centerline

MIN_TREE = 10.0  # mm: pieces of mask whose longest path is shorter are not listed
MIN_BRANCH = 5.0  # mm: side branches shorter than this are not listed
MAX_GAP = 5.0  # mm: breaks in a tree up to this long are bridged
CENTERING = 3  # the cost of a step is its length / radius ** CENTERING: higher keeps to the middle

# Finding the ostia. Coronary arteries taper, so an ostium is a wide end; and the right ostium lies at
# a nearly fixed place relative to the left one. Mean and SD (mm, RAS) over the 1000 ImageCAS scans'
# ostia annotated by Awakening ImageCAS.
OSTIUM_REACH = 10.0  # mm: the width of an end is its mean radius over this much vessel
RIGHT_FROM_LEFT, RIGHT_FROM_LEFT_SD = np.array([12.0, 25.0, -16.0]), 5.0
PLACE_WEIGHT, PLACE_CAP = 0.03, 30.0  # mm of radius per squared SD, and the most squared SDs counted
# Two trees that touch make one piece: nearly the whole mask, with two ends placed like the two ostia
# (99% of the pairs of ostia lie within 11 squared SDs).
TOUCHING_SHARE, TOUCHING_PLACE = 0.85, 11.0

_OFFSETS = np.array([o for o in np.ndindex(3, 3, 3) if o > (1, 1, 1)]) - 1  # half of the 26 neighbours


@dataclass
class Tree:
    """A vessel tree. Its voxels are numbered 0 to n-1, and a path is an array of them."""

    points: np.ndarray  # (n, 3) RAS mm, the voxel centres
    radius: np.ndarray  # (n,) mm, distance to the mask's boundary
    steps: tuple  # (a, b, mm): the voxel pairs that touch, and their distance
    name: str = ""
    root: int = 0
    branches: list = field(default_factory=list)  # the paths from the ostium to each tip
    bridged: int = 0  # breaks bridged

    def set_root(self, voxel: int) -> None:
        """Start the tree at this voxel, and find its branches from there."""
        self.root = int(voxel)
        self.branches = self._trace(self.root)

    def is_long(self) -> bool:
        """Whether it could hold a path worth listing, at a glance."""
        return np.linalg.norm(np.ptp(self.points, axis=0)) >= MIN_TREE / 2

    def nearest(self, point) -> tuple[float, int]:
        """The distance (mm) to the voxel nearest to a RAS point, and the voxel."""
        distance = np.linalg.norm(self.points - np.asarray(point, float), axis=1)
        return float(distance.min()), int(distance.argmin())

    def arc(self, path) -> np.ndarray:
        """The distance of each voxel of a path from its start, in mm."""
        return np.r_[0, np.cumsum(np.linalg.norm(np.diff(self.points[path], axis=0), axis=1))]

    def _graph(self):
        """The voxels as a graph, where steps near the wall cost more, so that the cheapest paths keep
        to the middle of the vessel."""
        a, b, mm = self.steps
        n = len(self.points)
        cost = mm / np.minimum(self.radius[a], self.radius[b]) ** CENTERING
        return coo_matrix((np.r_[cost, cost], (np.r_[a, b], np.r_[b, a])), shape=(n, n)).tocsr()

    def _split(self, roots) -> list["Tree"]:
        """Two trees that touch, apart: every voxel goes to the root it is cheaper to reach from."""
        owner = dijkstra(self._graph(), indices=roots, min_only=True, return_predecessors=True)[2]
        a, b, mm = self.steps
        trees = []
        for root in roots:
            mine = owner == root
            number = np.cumsum(mine) - 1  # each voxel's number in its new tree
            kept = mine[a] & mine[b]
            trees.append(Tree(self.points[mine], self.radius[mine],
                              (number[a[kept]], number[b[kept]], mm[kept]), root=int(number[root])))
        return trees

    def _trace(self, root: int) -> list:
        """The paths from root to every tip, longest first.

        The farthest voxel is the first tip. The voxels around its path are then done with, and the
        farthest of the others is the next tip, and so on.
        """
        n = len(self.points)
        total, previous = dijkstra(self._graph(), indices=root, return_predecessors=True)
        hop = np.linalg.norm(self.points - self.points[np.maximum(previous, 0)], axis=1)
        along = np.zeros(n)  # mm from the root along the path to each voxel
        for voxel in np.argsort(total, kind="stable")[1:]:  # a voxel's previous one comes before it
            along[voxel] = along[previous[voxel]] + hop[voxel]

        paths, on_path, todo = [], np.zeros(n, bool), np.ones(n, bool)
        on_path[root] = True
        while todo.any():
            candidates = np.flatnonzero(todo)
            tip = candidates[along[candidates].argmax()]
            path = [tip]
            while not on_path[path[-1]]:
                path.append(previous[path[-1]])
            new, joint = path[:], path[-1]
            if not paths or along[tip] - along[joint] >= max(MIN_BRANCH, 2 * self.radius[joint]):
                while path[-1] != root:
                    path.append(previous[path[-1]])
                paths.append(np.array(path[::-1]))
                on_path[new] = True
            distance, nearest = cKDTree(self.points[new]).query(self.points[candidates])
            todo[candidates[distance <= 1.5 * self.radius[new][nearest] + 1.0]] = False
        return sorted(paths, key=lambda path: -along[path[-1]])

    def _ends(self) -> list[tuple[int, float]]:
        """Every end of the tree as (voxel, width): the voxel farthest from any other, and the tips
        seen from there."""
        far = self._trace(0)[0][-1]
        paths = self._trace(far)
        ends = []
        for path in [paths[0]] + [path[::-1] for path in paths]:
            ends.append((int(path[0]), float(self.radius[path][self.arc(path) <= OSTIUM_REACH].mean())))
        return ends

    def _join(self, other: "Tree", a: int, b: int) -> None:
        """Add another piece of mask to this one, with a step from voxel a here to voxel b there."""
        n = len(self.points)
        gap = np.linalg.norm(self.points[a] - other.points[b])
        self.steps = tuple(np.concatenate(parts) for parts in zip(
            self.steps, (other.steps[0] + n, other.steps[1] + n, other.steps[2]), ([a], [b + n], [gap])))
        self.points = np.concatenate([self.points, other.points])
        self.radius = np.concatenate([self.radius, other.radius])
        self.bridged += 1


def _pieces(mask: np.ndarray, affine: np.ndarray) -> list[Tree]:
    """The connected pieces of a mask, largest first, without their branches."""
    spacing = np.linalg.norm(affine[:3, :3], axis=0)
    box = ndimage.find_objects(mask.astype(np.uint8))[0]
    start = np.array([s.start for s in box]) - 1
    labels, _ = ndimage.label(np.pad(mask[box], 1), structure=np.ones((3, 3, 3)))
    pieces = []
    for number, where in enumerate(ndimage.find_objects(labels), start=1):
        where = tuple(slice(s.start - 1, s.stop + 1) for s in where)
        inside = labels[where] == number
        voxels = np.argwhere(inside)
        # Distances are to the nearest voxel centre outside; the boundary is half a voxel nearer.
        radius = ndimage.distance_transform_edt(inside, sampling=spacing)[inside] - spacing.mean() / 2
        points = (voxels + start + [s.start for s in where]) @ affine[:3, :3].T + affine[:3, 3]
        index = np.full(inside.shape, -1)
        index[inside] = np.arange(len(voxels))
        a, b, mm = [], [], []
        for offset in _OFFSETS:
            other = index[tuple((voxels + offset).T)]  # the padding keeps this inside the array
            touching = np.flatnonzero(other >= 0)
            a.append(touching)
            b.append(other[touching])
            mm.append(np.full(len(touching), np.linalg.norm(offset * spacing)))
        pieces.append(Tree(points, np.maximum(radius, spacing.min() / 4),
                           (np.concatenate(a), np.concatenate(b), np.concatenate(mm))))
    return sorted(pieces, key=lambda piece: -len(piece.points))


def _find_ostia(pieces: list[Tree]) -> tuple[list[Tree], list[Tree]]:
    """The left and the right coronary tree, each with its ostium as root, or the only vessel there is;
    and the pieces left over.

    Among all pairs of ends, the two ostia are wide and placed like the usual left and right ones. They
    lie on two pieces, or on one if the trees touch, which is then split.
    """
    ends = [(i, voxel, width) for i, piece in enumerate(pieces) if piece.is_long()
            for voxel, width in piece._ends()]
    if not ends:
        return [], pieces
    owner, voxel, width = (np.array(column) for column in zip(*ends))
    for i in np.unique(owner):
        pieces[i].root = int(voxel[owner == i][width[owner == i].argmax()])
    place = np.array([pieces[i].points[v] for i, v in zip(owner, voxel)])
    away = (((place[None] - place[:, None] - RIGHT_FROM_LEFT) / RIGHT_FROM_LEFT_SD) ** 2).sum(axis=-1)
    score = width[:, None] + width[None] - PLACE_WEIGHT * np.minimum(away, PLACE_CAP)  # [left, right]
    size = np.array([len(piece.points) for piece in pieces])
    touching = (size[owner] > TOUCHING_SHARE * size.sum()) & (away <= TOUCHING_PLACE)
    score[(owner[:, None] == owner[None]) & ~touching] = -np.inf
    left, right = np.unravel_index(score.argmax(), score.shape)
    rest = [piece for i, piece in enumerate(pieces) if i not in (owner[left], owner[right])]
    if score[left, right] == -np.inf:  # one long piece, without two ostia
        return [pieces[owner[0]]], rest
    if owner[left] == owner[right]:
        return pieces[owner[left]]._split([int(voxel[left]), int(voxel[right])]), rest
    trees = [pieces[owner[left]], pieces[owner[right]]]
    trees[0].root, trees[1].root = int(voxel[left]), int(voxel[right])
    if away[left, right] >= PLACE_CAP:  # nothing fits the usual place: go by the side of the body
        trees.sort(key=lambda tree: tree.points[:, 0].mean())  # patient right is +x
    return trees, rest


def find_trees(mask: np.ndarray, affine: np.ndarray, max_gap: float = MAX_GAP) -> list[Tree]:
    """The vessel trees of a mask (anything above 0), each from a guess of its ostium.

    The first two are the "left" and "right" coronary trees, unless only one "vessel" is found.
    Pieces up to max_gap mm away from them are joined on, nearest first. Those left over follow, as
    "piece 3" and so on. Correct an ostium with Tree.set_root.
    """
    mask, affine = np.asarray(mask) > 0, np.asarray(affine, float)
    if not mask.any():
        return []
    pieces = _pieces(mask, affine)
    trees, rest = _find_ostia(pieces)
    main = len(trees)

    def gap(tree, piece):  # (mm, voxel of the tree, voxel of the piece) where they come nearest
        distance, voxel = cKDTree(tree.points).query(piece.points, distance_upper_bound=max_gap)
        return distance.min(), voxel[distance.argmin()], distance.argmin()

    gaps = {(t, p): gap(tree, piece) for t, tree in enumerate(trees) for p, piece in enumerate(rest)}
    while gaps:
        (t, p), (distance, a, b) = min(gaps.items(), key=lambda item: item[1][0])
        if not distance <= max_gap:
            break
        size = len(trees[t].points)
        trees[t]._join(rest[p], a, b)
        gaps = {key: value for key, value in gaps.items() if key[1] != p}
        for other in {key[1] for key in gaps}:  # the joined piece may be nearer to the others
            distance, a, b = gap(rest[p], rest[other])
            if distance < gaps[t, other][0]:
                gaps[t, other] = (distance, a + size, b)
        rest[p] = None
    for tree, name in zip(trees, ("left", "right") if len(trees) > 1 else ("vessel",)):
        tree.name = name
    for piece in rest:
        if piece is not None and piece.is_long():
            piece.name = f"piece {len(trees) + 1}"
            trees.append(piece)
    for tree in trees:
        tree.set_root(tree.root)
    return [t for i, t in enumerate(trees) if i < main or t.arc(t.branches[0])[-1] >= MIN_TREE]


def _resample(points: np.ndarray, *values) -> tuple:
    """Points (and values at them) every STEP mm along a polyline, after their arc length."""
    arc = np.r_[0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    s = np.arange(0, arc[-1] + 1e-6, STEP)
    return s, np.stack([np.interp(s, arc, points[:, d]) for d in range(3)], axis=1), *(
        np.interp(s, arc, value) for value in values)


def centerline(tree: Tree, path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """One path, smoothed: the distance from the ostium (mm), the point and the radius every STEP mm."""
    _, points, radius = _resample(tree.points[path], tree.radius[path])
    points, radius = (ndimage.gaussian_filter1d(x, SMOOTHING / STEP, axis=0, mode="nearest")
                      for x in (points, radius))
    return _resample(points, radius)  # smoothing shortens the path, so space the points again


def planes_along(points: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The tangent at each point of a centerline, and two axes (u, v) across it that twist as little
    as possible along the way."""
    tangent = np.gradient(points, axis=0)
    tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)
    u = np.cross(tangent[0], [0, 0, 1] if abs(tangent[0, 2]) < 0.9 else [1, 0, 0])
    us = []
    for t in tangent:
        u = u - u.dot(t) * t
        u /= np.linalg.norm(u)
        us.append(u)
    return tangent, np.array(us), np.cross(tangent, us)


def straighten(volume: np.ndarray, affine: np.ndarray, points: np.ndarray, order: int, outside=0):
    """A volume on planes perpendicular to a centerline: an array (n_planes, n, n), pixels PIXEL mm
    apart out to HALF_WIDTH mm either side. order: 1 for an image, 0 for a mask."""
    _, u, v = planes_along(points)
    offsets = np.arange(-HALF_WIDTH, HALF_WIDTH + PIXEL / 2, PIXEL)
    a, b = np.meshgrid(offsets, offsets, indexing="ij")
    grid = points[:, None, None] + a[..., None] * u[:, None, None] + b[..., None] * v[:, None, None]
    inverse = np.linalg.inv(affine)
    coords = (grid @ inverse[:3, :3].T + inverse[:3, 3]).transpose(3, 0, 1, 2)
    return ndimage.map_coordinates(volume, coords, order=order, cval=outside, prefilter=False)


def equivalent_radius(planes: np.ndarray, reach: float = 1.0) -> np.ndarray:
    """sqrt(area / pi) of a straightened mask at the centre of each plane, in mm.

    The area is that of the region covering the centre, or else the largest within `reach` mm of it;
    0 if there is none.
    """
    mid = planes.shape[1] // 2
    near = (np.hypot(*np.mgrid[-mid:mid + 1, -mid:mid + 1]) * PIXEL) <= reach
    radii = np.zeros(len(planes))
    for i, plane in enumerate(planes):
        regions, _ = ndimage.label(plane)
        candidates = regions[near & (regions > 0)]
        if candidates.size:
            region = regions[mid, mid] or np.bincount(candidates).argmax()
            radii[i] = np.sqrt((regions == region).sum() * PIXEL**2 / np.pi)
    return radii
