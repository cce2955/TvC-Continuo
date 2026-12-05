"""Mixed giant camera projection. Pure geometry; no guest writes.

The position and candidate 3x4 view matrix are adjacent in the known camera
region. Validate the complete matrix before using its translation or depth.
The focal constant retains the existing overlay's normal-camera calibration.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

GIANTS = frozenset((11, 22))
TEAMS = {"P1": 0, "P2": 0, "P3": 1, "P4": 1}


def visible_root(root):
    return (len(root) == 3 and all(math.isfinite(v) for v in root)
            and abs(root[0]) < 40 and abs(root[1]) < 40 and abs(root[2]) < 40)


def is_mixed_camera(fighters):
    """fighters: iterable of (raw slot, character ID, root XYZ)."""
    active = [(TEAMS[slot], cid) for slot, cid, root in fighters
              if slot in TEAMS and 1 <= cid <= 30 and visible_root(root)]
    return any(a != b and ca in GIANTS and cb not in GIANTS
               for a, ca in active for b, cb in active)


@dataclass(frozen=True)
class MixedProjection:
    matrix: tuple
    depth_sign: float
    origin_depth: float

    @classmethod
    def from_view(cls, matrix, camera_z):
        if (matrix is None or len(matrix) != 12 or not all(math.isfinite(v) for v in matrix)
                or not math.isfinite(camera_z) or abs(camera_z) < 0.5):
            return None
        rows = [matrix[i:i+3] for i in (0, 4, 8)]
        dot = lambda a,b: sum(x*y for x,y in zip(a,b))
        # Native view rows should be a rigid basis, not an actor scale, a
        # projection matrix, or zeroed memory during scene changes.
        if any(not 0.85 <= dot(row,row) <= 1.15 for row in rows):
            return None
        if any(abs(dot(rows[i],rows[j])) > 0.12 for i,j in ((0,1),(0,2),(1,2))):
            return None
        origin_depth = abs(matrix[11])
        if not max(0.5, abs(camera_z)*0.25) <= origin_depth <= abs(camera_z)*4.0:
            return None
        # Reject wildly implausible scene centers before using the new path.
        if abs(matrix[3]) > origin_depth*2 or abs(matrix[7]) > origin_depth*2:
            return None
        return cls(tuple(matrix), 1.0 if matrix[11] > 0 else -1.0, origin_depth)

    def project(self, x, y, z, cx, cy, focal, stretch):
        m = self.matrix
        if not all(math.isfinite(v) for v in (x,y,z,cx,cy,focal,stretch)) or focal <= 0 or stretch <= 0:
            return None
        vx = m[0]*x + m[1]*y + m[2]*z + m[3]
        vy = m[4]*x + m[5]*y + m[6]*z + m[7]
        depth = self.depth_sign*(m[8]*x + m[9]*y + m[10]*z + m[11])
        if depth < max(0.1, self.origin_depth*0.025):
            return None
        sx = cx + vx*focal*stretch/depth
        sy = cy - vy*focal/depth
        if not all(math.isfinite(v) and abs(v) < 1e7 for v in (sx,sy)):
            return None
        return int(sx), int(sy), depth, focal
