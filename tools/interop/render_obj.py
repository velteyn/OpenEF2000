"""Render a Wavefront OBJ as orthographic preview sheets.

Used to eyeball meshes extracted from EF2000's ``.3`` files without a GPU.

    python3 re/tools/render_obj.py mesh.obj -o preview.png
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import List, Sequence, Tuple

import numpy as np
from PIL import Image


def load_obj(path: str):
    verts: List[Tuple[float, float, float]] = []
    faces: List[Tuple[int, ...]] = []
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("v "):
                parts = line.split()
                verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
            elif line.startswith("f "):
                idx = []
                for token in line.split()[1:]:
                    idx.append(int(token.split("/")[0]) - 1)
                faces.append(tuple(idx))
    return np.asarray(verts, dtype=np.float64), faces


def rasterize(verts, faces, width, height, axes, flip_x=False, flip_y=True):
    """Orthographic projection along ``axes`` with a z-buffer and flat shading."""
    a, b, c = axes  # c is the depth axis pointing at the viewer
    p = verts[:, [a, b]]
    depth = verts[:, c]

    lo = p.min(axis=0)
    hi = p.max(axis=0)
    size = np.maximum(hi - lo, 1e-6)
    scale = min((width - 8) / size[0], (height - 8) / size[1])
    centre = (lo + hi) / 2
    xy = (p - centre) * scale
    xy[:, 0] = -xy[:, 0] if flip_x else xy[:, 0]
    xy[:, 1] = -xy[:, 1] if flip_y else xy[:, 1]
    xy[:, 0] += width / 2
    xy[:, 1] += height / 2

    color = np.zeros((height, width, 3), dtype=np.float64)
    zbuf = np.full((height, width), -np.inf)

    for face in faces:
        if len(face) < 3:
            continue
        for k in range(1, len(face) - 1):
            tri = (face[0], face[k], face[k + 1])
            pts = [xy[i] for i in tri]
            zs = [depth[i] for i in tri]
            # normal for shading
            v0 = np.array([verts[tri[1]][i] - verts[tri[0]][i] for i in range(3)])
            v1 = np.array([verts[tri[2]][i] - verts[tri[0]][i] for i in range(3)])
            n = np.cross(v0, v1)
            ln = np.linalg.norm(n)
            if ln < 1e-12:
                continue
            n /= ln
            light = np.array([0.35, 0.5, 0.79])
            shade = 0.35 + 0.65 * abs(float(np.dot(n, light)))
            col = np.array([0.62, 0.68, 0.78]) * shade

            xs = np.array([q[0] for q in pts])
            ys = np.array([q[1] for q in pts])
            x0, x1 = int(math.floor(xs.min())), int(math.ceil(xs.max()))
            y0, y1 = int(math.floor(ys.min())), int(math.ceil(ys.max()))
            x0 = max(x0, 0); y0 = max(y0, 0)
            x1 = min(x1, width - 1); y1 = min(y1, height - 1)
            if x1 < x0 or y1 < y0:
                continue
            gx, gy = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
            d = (xs[1] - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (ys[1] - ys[0])
            if abs(d) < 1e-9:
                continue
            w0 = ((xs[1] - gx) * (ys[2] - gy) - (xs[2] - gx) * (ys[1] - gy)) / d
            w1 = ((xs[2] - gx) * (ys[0] - gy) - (xs[0] - gx) * (ys[2] - gy)) / d
            w2 = 1.0 - w0 - w1
            inside = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
            if not inside.any():
                continue
            z = w0 * zs[0] + w1 * zs[1] + w2 * zs[2]
            sub = zbuf[y0:y1 + 1, x0:x1 + 1]
            better = inside & (z > sub)
            sub[better] = z[better]
            target = color[y0:y1 + 1, x0:x1 + 1]
            target[better] = col

    return np.clip(color * 255, 0, 255).astype(np.uint8)


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("obj")
    parser.add_argument("-o", "--output", default="preview.png")
    parser.add_argument("-s", "--size", type=int, default=420, help="tile size")
    args = parser.parse_args(argv)

    verts, faces = load_obj(args.obj)
    if len(verts) == 0:
        print("no vertices", file=sys.stderr)
        return 1
    print(f"{len(verts)} vertices, {len(faces)} faces")
    print("bounds", verts.min(axis=0), verts.max(axis=0))

    size = args.size
    views = [
        ((2, 0, 1), "side (x,z)"),
        ((2, 1, 0), "top (y,z)"),
        ((0, 1, 2), "front (x,y)"),
        ((2, 1, 0), "top mirrored"),
    ]
    tiles = [rasterize(verts, faces, size, size, v[0], flip_x=(i == 3))
             for i, v in enumerate(views)]
    sheet = np.concatenate(tiles, axis=1)
    Image.fromarray(sheet).save(args.output)
    print("wrote", args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
