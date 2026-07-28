"""FLUKA body cards -> canonical solid primitives.

Only the 9 body types actually present in the source .inp are handled
(confirmed by grep against the file: RCC, ZCC, XYP, XZP, YZP, TRC, PLA,
RPP, YCC). Every card's numeric parameters are literal in the source file
(flair's '!@what.N=' algebra lines are documentation comments only), so no
expression evaluation is needed here.

FLUKA half-space sign convention used throughout (standard FLUKA CG
convention, consistent with how the source file's own zone expressions
read, e.g. 'pLn' cutting the nozzle tip below z=-100 is used as '+pLn'):
for a plane through point P0 with normal n, the body (the '+' / inside
sense) is the half-space {P : (P - P0)*n <= 0} -- i.e. XYP z0 is inside for
Z <= z0, XZP y0 is inside for Y <= y0, YZP x0 is inside for X <= x0, PLA is
the general point+normal case.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .cards import RawLine

# body types that are finite primitives directly (no envelope needed)
FINITE_TYPES = {"RPP", "RCC", "TRC"}
# infinite half-space plane types (need an envelope box to become finite)
PLANE_TYPES = {"XYP", "XZP", "YZP", "PLA"}
# infinite circular cylinder types (need an envelope length along the axis)
INF_CYL_TYPES = {"ZCC", "YCC"}

KNOWN_TYPES = FINITE_TYPES | PLANE_TYPES | INF_CYL_TYPES


@dataclass
class Body:
    name: str
    kind: str
    params: list[float]
    lineno: int

    # --- canonical geometric fields, filled in by classify() ---
    # for RPP: box
    box_center: np.ndarray | None = None
    box_half: np.ndarray | None = None
    # for RCC/TRC: tube/cone along an arbitrary axis
    axis_base: np.ndarray | None = None
    axis_unit: np.ndarray | None = None
    axis_length: float | None = None
    r1: float | None = None
    r2: float | None = None
    # for XYP/XZP/YZP/PLA: point + inward-half-space normal
    plane_point: np.ndarray | None = None
    plane_normal: np.ndarray | None = None
    # for ZCC/YCC: infinite cylinder axis direction + center point on axis
    cyl_axis: np.ndarray | None = None  # unit vector, e.g. (0,0,1) for ZCC
    cyl_center2d: tuple[float, float] | None = None
    cyl_radius: float | None = None

    def classify(self) -> None:
        p = self.params
        if self.kind == "RPP":
            xmin, xmax, ymin, ymax, zmin, zmax = p
            self.box_center = np.array(
                [(xmin + xmax) / 2, (ymin + ymax) / 2, (zmin + zmax) / 2]
            )
            self.box_half = np.array(
                [(xmax - xmin) / 2, (ymax - ymin) / 2, (zmax - zmin) / 2]
            )
        elif self.kind in ("RCC", "TRC"):
            x0, y0, z0, dx, dy, dz = p[:6]
            base = np.array([x0, y0, z0])
            axis_vec = np.array([dx, dy, dz])
            length = float(np.linalg.norm(axis_vec))
            unit = axis_vec / length if length > 0 else np.array([0.0, 0.0, 1.0])
            self.axis_base = base
            self.axis_unit = unit
            self.axis_length = length
            if self.kind == "RCC":
                self.r1 = self.r2 = p[6]
            else:  # TRC
                self.r1, self.r2 = p[6], p[7]
        elif self.kind == "XYP":
            (z0,) = p
            self.plane_point = np.array([0.0, 0.0, z0])
            self.plane_normal = np.array([0.0, 0.0, 1.0])
        elif self.kind == "XZP":
            (y0,) = p
            self.plane_point = np.array([0.0, y0, 0.0])
            self.plane_normal = np.array([0.0, 1.0, 0.0])
        elif self.kind == "YZP":
            (x0,) = p
            self.plane_point = np.array([x0, 0.0, 0.0])
            self.plane_normal = np.array([1.0, 0.0, 0.0])
        elif self.kind == "PLA":
            nx, ny, nz, x0, y0, z0 = p
            n = np.array([nx, ny, nz])
            norm = np.linalg.norm(n)
            self.plane_normal = n / norm if norm > 0 else n
            self.plane_point = np.array([x0, y0, z0])
        elif self.kind == "ZCC":
            x0, y0, r = p
            self.cyl_axis = np.array([0.0, 0.0, 1.0])
            self.cyl_center2d = (x0, y0)
            self.cyl_radius = r
        elif self.kind == "YCC":
            x0, z0, r = p
            self.cyl_axis = np.array([0.0, 1.0, 0.0])
            self.cyl_center2d = (x0, z0)
            self.cyl_radius = r
        else:
            raise ValueError(f"line {self.lineno}: unhandled body type {self.kind!r}")


_EXPECTED_NPARAMS = {
    "RPP": 6,
    "RCC": 7,
    "TRC": 8,
    "XYP": 1,
    "XZP": 1,
    "YZP": 1,
    "PLA": 6,
    "ZCC": 3,
    "YCC": 3,
}


def parse_bodies(lines: list[RawLine]) -> dict[str, Body]:
    """Body cards occasionally wrap their trailing numeric field(s) onto a
    following line with no continuation marker (seen for high-precision
    PLA cutter planes, e.g. 'PLA pEARC1a ...' at line 992 wrapping one
    more float onto line 993) -- any line that doesn't start with a known
    body-type keyword or a '$' pragma is folded into the previous card."""
    bodies: dict[str, Body] = {}
    pending: tuple[str, str, list[str], int] | None = None  # kind, name, toks, lineno

    def flush():
        nonlocal pending
        if pending is None:
            return
        kind, name, toks, lineno = pending
        nums = [float(x) for x in toks]
        expected = _EXPECTED_NPARAMS[kind]
        if len(nums) != expected:
            raise ValueError(
                f"line {lineno}: {kind} {name} has {len(nums)} params, "
                f"expected {expected}: {toks!r}"
            )
        if name in bodies:
            raise ValueError(f"line {lineno}: duplicate body name {name!r}")
        b = Body(name=name, kind=kind, params=nums, lineno=lineno)
        b.classify()
        bodies[name] = b
        pending = None

    for rl in lines:
        toks = rl.text.split()
        if not toks:
            continue
        kind = toks[0]
        if kind.startswith("$"):
            # flair GUI bookkeeping pragma ($start_translat/$end_translat/
            # $start_transform/$end_transform etc.) -- not a FLUKA card.
            # Captured separately for cross-validation in lattice.py.
            continue
        if kind in KNOWN_TYPES:
            flush()
            pending = (kind, toks[1], toks[2:], rl.lineno)
        else:
            if pending is None:
                raise ValueError(
                    f"line {rl.lineno}: unexpected body-section token "
                    f"{kind!r} with no card to continue: {rl.text!r}"
                )
            _, _, prev_toks, _ = pending
            prev_toks.extend(toks)
    flush()
    return bodies
