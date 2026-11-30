"""Reader/interpreter for Digital Image Design ``.3`` shape files.

The format is documented by the 3View SDK (krishty.com/taw/3view_en) -- see
``libTFX/ADF Shape.cpp`` (container) and ``ADF Shape executeBytecode.hpp``
(bytecode). This module is an independent Python re-implementation of the parts
needed to extract static geometry.

A ``.3`` file is:

* a big-endian stream of 16-bit words,
* a 16-word header with LOD distances and a hard-coded texture name,
* one or more LODs, each a ``XYZLimit`` count followed by bytecode for a small
  virtual machine,
* the VM writes raw XYZ positions and draws triangles/quads/polygons from them.

Only the geometry-producing instructions are implemented; texture, fog and
rasterizer state are parsed but ignored.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# container
# ---------------------------------------------------------------------------


class ShapeError(Exception):
    pass


@dataclass
class Lod:
    minimal_distance: int
    maximal_distance: int
    xyz_limit: int
    begin: int  # word index of first opcode
    end: int  # word index one past the last word

    def __str__(self) -> str:
        return (
            f"LOD {self.minimal_distance}..{self.maximal_distance}"
            f" xyz<{self.xyz_limit} words[{self.begin}:{self.end}]"
        )


@dataclass
class Shape:
    words: List[int]
    lods: List[Lod]
    class_id: int
    rendering_priority: int
    texture_name: Optional[str]

    @classmethod
    def parse(cls, data: bytes) -> "Shape":
        if len(data) < 80:
            raise ShapeError(f"shape too small ({len(data)} bytes)")
        n = len(data) // 2
        words = list(struct.unpack(f">{n}H", data[: n * 2]))

        # --- header: LOD distances, terminated by 0x7FFF ---------------------
        lods: List[Lod] = []
        minimal = _s16(words[0])
        maximal = _s16(words[1])
        i = 2
        lods.append(Lod(minimal, maximal, 0, 0, 0))
        while i < 32 and words[i] != 0 and words[i] != 0x7FFF and len(lods) < 4:
            lods.append(Lod(maximal, _s16(words[i]), 0, 0, 0))
            maximal = _s16(words[i])
            i += 1
        while i < 32 and words[i] != 0x7FFF:
            i += 1

        rendering_priority = _s16(words[8])
        class_id = words[16]

        # --- hard-coded texture name (words 28..32, endianness is swapped) ---
        texture_name = None
        if (words[28] & 0xFF00) in (0x2100, 0x3100):
            chars = [
                words[28] & 0x00FF,
                words[29] >> 8,
                words[29] & 0x00FF,
                words[30] >> 8,
                words[30] & 0x00FF,
                words[31] >> 8,
                words[31] & 0x00FF,
                words[32] >> 8,
            ]
            texture_name = bytes(c & 0xFF for c in chars).split(b"\0")[0].decode("latin-1")

        # --- LOD table -------------------------------------------------------
        if class_id in (0x0000, 0x0004, 0x0020):
            for k, lod in enumerate(lods):
                cursor = 17 + k
                if cursor >= len(words):
                    raise ShapeError("truncated LOD table")
                target = cursor + words[cursor] // 2
                if target >= len(words):
                    raise ShapeError(f"LOD {k} past end of file")
                lod.xyz_limit = words[target]
                lod.begin = target + 1
        else:
            for k, lod in enumerate(lods):
                if 17 + k >= len(words):
                    raise ShapeError("truncated LOD table")
                target = 16 + 2 * words[17 + k]
                if target >= len(words):
                    raise ShapeError(f"LOD {k} past end of file")
                lod.xyz_limit = words[target]
                lod.begin = target + 1

        # Each LOD's bytecode ends where the next LOD begins.
        begins = sorted({lod.begin for lod in lods})
        for lod in lods:
            nxt = next((b for b in begins if b > lod.begin), len(words))
            lod.end = nxt

        return cls(words, lods, class_id, rendering_priority, texture_name)


def _s16(value: int) -> int:
    return value - 0x10000 if value & 0x8000 else value


# ---------------------------------------------------------------------------
# opcodes
# ---------------------------------------------------------------------------

#: number of operand words, or a callable ``f(words, ip) -> count`` for
#: variable-length instructions. ``ip`` points at the first operand word.
STATIC_OPERANDS: Dict[int, int] = {
    0x00: 0,  # return
    0x01: 3,  # flat-shaded line
    0x02: 4,  # flat-shaded triangle
    0x03: 5,  # flat-shaded quad
    0x07: 1,  # jump
    0x08: 1,  # call
    0x15: 4,  # jump if triangle visible
    0x1A: 5,  # transparent triangle
    0x1B: 6,  # transparent quad
    0x1F: 9,  # stare
    0x20: 2,
    0x21: 2,
    0x22: 2,
    0x24: 2,
    0x25: 2,
    0x26: 2,
    0x27: 2,
    0x2D: 2,
    0x30: 1,
    0x33: 2,
    0x34: 2,
    0x37: 1,
    0x38: 5,  # flat-shaded disc
    0x39: 4,  # points
    0x3E: 6,  # transparent disc
    0x3F: 2,
    0x40: 2,
    0x41: 2,
    0x42: 2,
    0x43: 2,
    0x45: 2,
    0x48: 1,
    0x49: 11,  # transformed submesh
    0x4B: 2,
    0x4C: 2,  # fetch triangle colors
    0x4D: 3,  # Gouraud triangle
    0x4E: 2,  # fetch quad colors
    0x4F: 4,  # Gouraud quad
    0x51: 2,  # pylon position
    0x52: 3,
    0x54: 0,
    0x5A: 4,
    0x5C: 3,  # sphere
    0x5D: 4,
    0x61: 2,  # transform XYZ
    0x62: 4,  # write random XYZ
    0x63: 3,
    0x64: 1,
    0x65: 1,
    0x66: 1,
    0x67: 2,
    0x68: 2,
    0x69: 2,
    0x6A: 4,
    0x6B: 2,
    0x6C: 2,
    0x6D: 2,
    0x6E: 3,
    0x6F: 3,
    0x70: 3,
    0x71: 3,
    0x72: 4,
    0x74: 0,
    0x75: 1,
    0x76: 1,
    0x77: 9,
    0x7B: 1,
    0x7C: 1,
    0x7D: 5,
    0x7E: 6,
    0x80: 3,
    0x81: 4,
    0x83: 4,
    0x84: 0,
    0x85: 1,
    0x86: 2,
    0x87: 1,
    0x8B: 0,
    0x8C: 0,
    0x93: 1,
    0x94: 2,
    0x95: 3,
    0x96: 3,
    0x97: 2,
    0x98: 1,
    0x9D: 3,
    0x9E: 4,
    0xA2: 5,
    0xA3: 1,
    0xA7: 3,
    0xA8: 0,
}

#: opcodes taking "<count> then <count> indices"
COUNTED_INDICES = (0x04, 0x2F, 0x31, 0x32, 0x73, 0x88, 0x8D, 0x8E)

#: which coordinate axes each delta-write opcode updates, in operand order
_DELTA_AXES = {
    0x63: (0, 1, 2),  # XYZ
    0x64: (0,),  # X
    0x65: (1,),  # Y
    0x66: (2,),  # Z
    0x67: (0, 1),  # XY
    0x68: (0, 2),  # XZ
    0x69: (1, 2),  # YZ
    0x6A: (0, 1, 2),  # random XYZ
    0x6B: (0,),  # random X
    0x6C: (1,),  # random Y
    0x6D: (2,),  # random Z
    0x6E: (0, 1),  # random XY
    0x6F: (0, 2),  # random XZ
    0x70: (1, 2),  # random YZ
}


def operand_size(words: Sequence[int], ip: int) -> int:
    """Number of operand words for the instruction whose opcode is at ip-1."""
    opcode = words[ip - 1]
    if opcode in STATIC_OPERANDS:
        return STATIC_OPERANDS[opcode]
    if opcode in (0x2E, 0x47):  # fetch polygon UV: <texture> <count> <count> * (u, v)
        return 2 + 2 * words[ip + 1]
    if opcode in COUNTED_INDICES:
        return 1 + words[ip]
    if opcode == 0x53:  # write XYZs: <count> <base> <count>*<x,y,z>
        return 2 + 3 * words[ip]
    if opcode == 0x5F:  # spheres
        return 1 + 3 * words[ip]
    if opcode == 0x60:  # transparent spheres
        return 1 + 4 * words[ip]
    if opcode == 0x7F:  # random XYZs
        return 2 + 4 * words[ip + 1]
    if opcode == 0x9F:  # polygon material
        kind = words[ip + 2]
        extra = {1: 3, 2: 4, 3: 8}.get(kind, 0)
        return 3 + extra
    if opcode == 0xFF:
        return 0
    raise ShapeError(f"unknown opcode 0x{opcode:04X} at word {ip - 1}")


def walk(words: Sequence[int], begin: int, end: int) -> int:
    """Linear sweep over an LOD's bytecode; returns the index of the 0xFFFF."""
    ip = begin
    while ip < end:
        opcode = words[ip]
        ip += 1
        if opcode == 0xFFFF:
            return ip - 1
        ip += operand_size(words, ip)
        if ip > end:
            raise ShapeError("bytecode overruns its LOD")
    raise ShapeError("bytecode lacks a 0xFFFF terminator")


# ---------------------------------------------------------------------------
# virtual machine
# ---------------------------------------------------------------------------

XYZ_LIMIT = 768


@dataclass
class Triangle:
    """One rasterized triangle in object space."""

    a: Tuple[float, float, float]
    b: Tuple[float, float, float]
    c: Tuple[float, float, float]
    colors: Tuple[int, int, int]
    textured: bool = False
    uvs: Tuple[Tuple[int, int], ...] = ()
    sprite: bool = False
    texture_slot: int = 0

    @property
    def key(self):
        return tuple(sorted((self.a, self.b, self.c)))


@dataclass
class Mesh:
    triangles: List[Triangle] = field(default_factory=list)
    raw: List[Tuple[int, int, int]] = field(default_factory=list)
    opcodes: Dict[int, int] = field(default_factory=dict)

    def bounds(self):
        pts = [p for t in self.triangles if not t.sprite for p in (t.a, t.b, t.c)]
        if not pts:
            return None
        return (
            tuple(min(p[i] for p in pts) for i in range(3)),
            tuple(max(p[i] for p in pts) for i in range(3)),
        )


class _Routine:
    __slots__ = ("return_ip", "basis", "offset", "sprite")

    def __init__(self, return_ip, basis, offset, sprite=False):
        self.return_ip = return_ip
        #: object-space basis vectors of the current transformation
        self.basis = basis
        #: object-space translation
        self.offset = offset
        #: billboards face the viewer, so their vertices are not object space
        self.sprite = sprite

    def copy(self):
        return _Routine(self.return_ip, self.basis, self.offset, self.sprite)


IDENTITY = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def execute(
    shape: Shape,
    lod_index: int = 0,
    parameters: Sequence[int] = (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    distance: int = 0,
    time_of_day: int = 3,
    max_steps: int = 5_000_000,
    trace: Optional[List[Tuple[int, int, int]]] = None,
) -> Mesh:
    """Interpret one LOD and collect every triangle it draws."""
    lod = shape.lods[lod_index]
    words = shape.words
    mesh = Mesh()

    raw = [[0, 0, 0] for _ in range(XYZ_LIMIT)]
    transformed = [[0.0, 0.0, 0.0] for _ in range(XYZ_LIMIT)]
    last_raw = [0]
    colors = [0] * 40
    uvs: List[Tuple[int, int]] = []
    current_texture = 0
    scale = 1.0
    current_parameter = parameters[0]
    stack: List[_Routine] = [_Routine(None, IDENTITY, (0.0, 0.0, 0.0))]

    def transform(basis, offset, p):
        x, y, z = p
        bx, by, bz = basis
        return (
            bx[0] * x + by[0] * y + bz[0] * z + offset[0],
            bx[1] * x + by[1] * y + bz[1] * z + offset[1],
            bx[2] * x + by[2] * y + bz[2] * z + offset[2],
        )

    def emit(indices, color_indices, want_texture=False):
        routine = stack[-1]
        pts = [transform(routine.basis, routine.offset, raw[i]) for i in indices]
        cs = [colors[c] for c in color_indices]
        # The primitive opcode decides whether UVs are used; flat-shaded
        # primitives ignore any UVs left by an earlier 0x2E/0x47.
        textured = want_texture and current_texture_used[0] and len(uvs) >= len(pts)
        for k in range(1, len(pts) - 1):
            tri_colors = (cs[0], cs[k], cs[k + 1]) if len(cs) > 2 else (cs[0], cs[0], cs[0])
            mesh.triangles.append(
                Triangle(pts[0], pts[k], pts[k + 1], tri_colors, textured,
                         tuple(uvs[: len(pts)]), routine.sprite, current_texture)
            )

    current_texture_used = [False]

    ip = lod.begin
    steps = 0
    while True:
        steps += 1
        if steps > max_steps:
            raise ShapeError("shape exceeded its instruction budget")
        if ip >= lod.end:
            raise ShapeError("bytecode ran past the end of the LOD")

        opcode = words[ip]
        ip += 1
        mesh.opcodes[opcode] = mesh.opcodes.get(opcode, 0) + 1
        if trace is not None:
            trace.append((ip - 1, opcode, len(stack)))

        # ---- flow control ------------------------------------------------
        # Branch targets are relative to the operand word that holds the
        # offset (documented as "<offset> - 2 B relative to the end of the
        # instruction"), which the data confirms for every model.
        if opcode == 0xFFFF:
            break
        if opcode == 0x00:  # return
            top = stack.pop()
            if top.return_ip is None:
                break
            ip = top.return_ip
            continue
        if opcode == 0x07:  # jump
            ip += _s16(words[ip]) // 2
            continue
        if opcode == 0x08:  # call
            target = ip + _s16(words[ip]) // 2
            routine = stack[-1].copy()
            routine.return_ip = ip + 1
            stack.append(routine)
            ip = target
            continue
        if opcode == 0x15:  # jump if triangle is visible
            offset = _s16(words[ip + 3])
            ip += 3
            ip += offset // 2
            continue

        def _take(condition, call=False):
            """Branch helper for 2-operand instructions: <value> <offset>."""
            nonlocal ip
            offset = _s16(words[ip + 1])
            if condition:
                if call:
                    routine = stack[-1].copy()
                    routine.return_ip = ip + 2
                    stack.append(routine)
                ip += 1 + offset // 2
            else:
                ip += 2

        if opcode in (0x20, 0x21, 0x22):  # parameter comparisons
            reference = words[ip]
            _take({0x20: current_parameter < reference,
                   0x21: current_parameter == reference,
                   0x22: current_parameter > reference}[opcode])
            continue
        if opcode in (0x24, 0x25):  # conditional submesh
            reference = words[ip]
            _take(current_parameter == reference if opcode == 0x24
                  else current_parameter > reference, call=True)
            continue
        if opcode in (0x26, 0x27):  # distance comparisons
            threshold = words[ip]
            _take(distance <= threshold if opcode == 0x26 else distance >= threshold)
            continue
        if opcode in (0x3F, 0x40, 0x42):  # time-of-day submesh
            time = words[ip]
            mask = 1 << time_of_day
            _take({0x3F: time == mask, 0x40: time > mask, 0x42: time > mask}[opcode],
                  call=True)
            continue
        if opcode in (0x43, 0x45):  # time-of-day jump
            time = words[ip]
            _take(time > (1 << time_of_day))
            continue
        if opcode == 0x94:  # unknown, then conditional submesh
            offset = _s16(words[ip + 1])
            routine = stack[-1].copy()
            routine.return_ip = ip + 2
            stack.append(routine)
            ip += 1 + offset // 2
            continue
        if opcode == 0x2D:  # displaced submesh
            position_index = words[ip]
            offset = _s16(words[ip + 1])
            routine = stack[-1].copy()
            routine.return_ip = ip + 2
            t = raw[position_index]
            routine.offset = (
                routine.offset[0] + t[0],
                routine.offset[1] + t[1],
                routine.offset[2] + t[2],
            )
            stack.append(routine)
            ip += 1 + offset // 2
            continue
        if opcode == 0x48:  # select active parameter
            index = words[ip]
            ip += 1
            current_parameter = parameters[index] if index < len(parameters) else 0
            continue
        if opcode in (0x41, 0x76, 0x7B, 0x7C):  # conditional jump, assumed true
            ip += _s16(words[ip]) // 2
            continue
        if opcode in (0x87, 0x93):  # conditional submesh, assumed true
            offset = _s16(words[ip])
            routine = stack[-1].copy()
            routine.return_ip = ip + 1
            stack.append(routine)
            ip += offset // 2
            continue
        if opcode in (0x1F, 0x77):  # make subsequent geometry face the viewer
            stack[-1].basis = (
                (scale, 0.0, 0.0),
                (0.0, scale, 0.0),
                (0.0, 0.0, scale),
            )
            stack[-1].sprite = True
            ip += 9
            continue
        if opcode == 0x4B:  # staring submesh
            offset = _s16(words[ip + 1])
            target = ip + 1 + offset // 2
            routine = stack[-1].copy()
            routine.return_ip = ip + 2
            routine.sprite = True
            routine.basis = (
                (scale, 0.0, 0.0),
                (0.0, scale, 0.0),
                (0.0, 0.0, scale),
            )
            stack.append(routine)
            ip = target
            continue
        if opcode == 0x49:  # transformed submesh
            roll, pitch, yaw = words[ip], words[ip + 1], words[ip + 2]
            position_index = words[ip + 9]
            offset = _s16(words[ip + 10])
            basis = _rot(roll, pitch, yaw)
            routine = stack[-1].copy()
            routine.return_ip = ip + 11
            t = raw[position_index]
            routine.basis = tuple(
                tuple(sum(basis[r][c] * routine.basis[c][k] for c in range(3)) for k in range(3))
                for r in range(3)
            )
            routine.offset = (
                routine.offset[0] + t[0],
                routine.offset[1] + t[1],
                routine.offset[2] + t[2],
            )
            stack.append(routine)
            ip += 10 + offset // 2
            continue

        # ---- vertex writers ---------------------------------------------
        if opcode == 0x53:
            count = words[ip]
            base = words[ip + 1]
            cursor = ip + 2
            for k in range(count):
                idx = base + k
                raw[idx] = [
                    _s16(words[cursor]),
                    _s16(words[cursor + 1]),
                    _s16(words[cursor + 2]),
                ]
                cursor += 3
            ip = cursor
            continue
        if opcode == 0x62:  # write random XYZ
            index = words[ip]
            raw[index] = [_s16(words[ip + 1]), _s16(words[ip + 2]), _s16(words[ip + 3])]
            last_raw[0] = index
            ip += 4
            continue
        if 0x63 <= opcode <= 0x70:  # delta-compressed vertex writes
            axes = _DELTA_AXES[opcode]
            with_index = opcode >= 0x6A
            size = len(axes) + (1 if with_index else 0)
            base = raw[last_raw[0]]
            new_xyz = list(base)
            for slot, axis in enumerate(axes):
                new_xyz[axis] = base[axis] + _s16(words[ip + slot])
            index = words[ip + size - 1] if with_index else last_raw[0] + 1
            ip += size
            raw[index] = new_xyz
            last_raw[0] = index
            continue
        if opcode == 0x7F:  # write random XYZs
            count = words[ip + 1]
            cursor = ip + 2
            for _ in range(count):
                index = words[cursor]
                raw[index] = [
                    _s16(words[cursor + 1]),
                    _s16(words[cursor + 2]),
                    _s16(words[cursor + 3]),
                ]
                last_raw[0] = index
                cursor += 4
            ip = cursor
            continue
        if opcode == 0x61:  # transform XYZ (no-op in object space)
            ip += 2
            continue

        # ---- state -------------------------------------------------------
        if opcode == 0x30:
            scale = float(words[ip])
            ip += 1
            continue
        if opcode == 0x31:  # push polygon colors
            count = words[ip]
            for k in range(count):
                colors[k] = words[ip + 1 + k]
            ip += 1 + count
            continue
        if opcode in (0x2E, 0x47):  # fetch polygon UV
            current_texture = 0 if opcode == 0x2E else words[ip]
            count = words[ip + 1]
            uvs = [
                (words[ip + 2 + 2 * k], words[ip + 3 + 2 * k]) for k in range(count)
            ]
            ip += 2 + 2 * count
            current_texture_used[0] = True
            continue
        if opcode == 0x83:
            ip += 4
            continue
        if opcode == 0x84:
            continue
        if opcode == 0x4C:  # fetch triangle colors
            colors[0] = words[ip] & 0xFF
            colors[1] = words[ip] >> 8
            colors[2] = words[ip + 1] & 0xFF
            ip += 2
            continue
        if opcode == 0x4E:  # fetch quad colors
            colors[0] = words[ip] & 0xFF
            colors[1] = words[ip] >> 8
            colors[2] = words[ip + 1] & 0xFF
            colors[3] = words[ip + 1] >> 8
            ip += 2
            continue
        if opcode == 0x37:  # fog distance
            ip += 1
            continue
        if opcode == 0x98:
            ip += 1
            continue
        if opcode == 0xA7:
            ip += 3
            continue
        if opcode == 0xA8:
            continue

        # ---- geometry ----------------------------------------------------
        if opcode in (0x02, 0x5A):  # flat-shaded triangle
            color = words[ip]
            indices = [words[ip + 1], words[ip + 2], words[ip + 3]]
            ip += 4
            colors[0] = colors[1] = colors[2] = color
            emit(indices, [0, 1, 2])
            continue
        if opcode == 0x03:  # flat-shaded quad
            color = words[ip]
            indices = [words[ip + 1 + k] for k in range(4)]
            ip += 5
            colors[0] = colors[1] = colors[2] = colors[3] = color
            emit(indices, [0, 1, 2, 3])
            continue
        if opcode == 0x04:  # flat-shaded polygon
            color = words[ip]
            n = words[ip + 1]
            indices = [words[ip + 2 + k] for k in range(n)]
            ip += 2 + n
            colors[:n] = [color] * n
            emit(indices, list(range(n)))
            continue
        if opcode == 0x01:  # line
            ip += 3
            continue
        if opcode in (0x4D, 0x80):  # Gouraud triangle
            indices = [words[ip], words[ip + 1], words[ip + 2]]
            ip += 3
            emit(indices, [0, 1, 2])
            continue
        if opcode in (0x4F, 0x81):  # Gouraud quad
            indices = [words[ip + k] for k in range(4)]
            ip += 4
            emit(indices, [0, 1, 2, 3])
            continue
        if opcode == 0x32:  # Gouraud polygon
            n = words[ip]
            indices = [words[ip + 1 + k] for k in range(n)]
            ip += 1 + n
            emit(indices, list(range(n)))
            continue
        if opcode in (0x71, 0x9D):  # next flat-shaded triangle
            indices = [words[ip], words[ip + 1], words[ip + 2]]
            ip += 3
            emit(indices, [0, 1, 2])
            continue
        if opcode in (0x72, 0x9E):
            indices = [words[ip + k] for k in range(4)]
            ip += 4
            emit(indices, [0, 1, 2, 3])
            continue
        if opcode == 0x73:
            n = words[ip]
            indices = [words[ip + 1 + k] for k in range(n)]
            ip += 1 + n
            emit(indices, list(range(n)))
            continue
        if opcode in (0x2F, 0x88, 0x8E, 0x8D):  # textured polygons
            n = words[ip]
            indices = [words[ip + 1 + k] for k in range(n)]
            ip += 1 + n
            emit(indices, [0, 0, 0] + [0] * (n - 3), True)
            continue
        if opcode in (0x33, 0x34, 0x95, 0x96, 0x39, 0x38, 0x7D, 0x3E, 0x7E, 0x5C, 0x5D, 0x5F, 0x60, 0xA2):
            ip += operand_size(words, ip)
            continue

        # ---- known but irrelevant / unknown -----------------------------
        ip += operand_size(words, ip)

    return mesh


def _rot(roll: int, pitch: int, yaw: int):
    import math

    r = roll * 2.0 * math.pi / 65536.0
    p = pitch * 2.0 * math.pi / 65536.0
    y = yaw * 2.0 * math.pi / 65536.0
    cr, sr = math.cos(r), math.sin(r)
    cp, sp = math.cos(p), math.sin(p)
    cy, sy = math.cos(y), math.sin(y)
    rz = ((cr, -sr, 0.0), (sr, cr, 0.0), (0.0, 0.0, 1.0))
    ry = ((cp, 0.0, sp), (0.0, 1.0, 0.0), (-sp, 0.0, cp))
    rx = ((1.0, 0.0, 0.0), (0.0, cy, -sy), (0.0, sy, cy))

    def mul(a, b):
        return tuple(
            tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3))
            for i in range(3)
        )

    return mul(rz, mul(ry, rx))


# ---------------------------------------------------------------------------
# export
# ---------------------------------------------------------------------------


def to_obj(mesh: Mesh, name: str = "shape", include_sprites: bool = False) -> str:
    lines = [f"# {name}", f"o {name}"]
    index = {}
    verts: List[str] = []
    faces: List[str] = []

    def vertex(p):
        if p not in index:
            index[p] = len(verts) + 1
            verts.append(f"v {p[0]:.3f} {p[1]:.3f} {p[2]:.3f}")
        return index[p]

    for tri in mesh.triangles:
        if tri.sprite and not include_sprites:
            continue
        i = [vertex(tri.a), vertex(tri.b), vertex(tri.c)]
        faces.append("f %d %d %d" % tuple(i))

    return "\n".join(lines + verts + faces) + "\n"


def main(argv: Sequence[str]) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shape", help=".3 file")
    parser.add_argument("-o", "--output", help="write Wavefront OBJ here")
    parser.add_argument("-l", "--lod", type=int, default=0)
    parser.add_argument(
        "-p",
        "--parameter",
        type=int,
        default=0,
        help="value for shape parameters (repeatable)",
        action="append",
    )
    parser.add_argument("-d", "--distance", type=int, default=0)
    parser.add_argument("--info", action="store_true", help="print header and LODs")
    parser.add_argument("--sprites", action="store_true",
                        help="include view-facing billboards in the export")
    args = parser.parse_args(argv)

    with open(args.shape, "rb") as f:
        data = f.read()
    shape = Shape.parse(data)

    if args.info:
        print(f"class 0x{shape.class_id:04X}  priority {shape.rendering_priority}"
              f"  texture {shape.texture_name!r}")
        for k, lod in enumerate(shape.lods):
            print(f"  [{k}] {lod}")
            try:
                stop = walk(shape.words, lod.begin, lod.end)
                print(f"      verified, 0xFFFF at word {stop}")
            except ShapeError as exc:
                print(f"      verify failed: {exc}")

    params = list(args.parameter or [0])
    params += [0] * (19 - len(params))
    mesh = execute(shape, args.lod, params, args.distance)
    print(f"triangles: {len(mesh.triangles)}  bounds: {mesh.bounds()}")
    if args.output:
        with open(args.output, "w") as f:
            f.write(to_obj(mesh, include_sprites=args.sprites))
        print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(__import__("sys").argv[1:]))
