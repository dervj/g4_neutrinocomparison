"""Shared local-shape-frame -> global-frame transform helpers, used by both
the GDML writer and the VTK overlap checker so the two stay consistent."""
from __future__ import annotations

import numpy as np

from .bodies import Body

# Half-extent (cm) used to turn FLUKA's infinite half-space planes (XYP/
# XZP/YZP/PLA) and infinite cylinders (ZCC/YCC) into finite GDML solids.
# Chosen well beyond the detailed geometry's extent (~110 m max from the
# lattice placements, ~7 m max body radius) without approaching FLUKA's own
# world-boundary bodies (outerb/innerb, +-3e8/2e8 cm -- deliberately not
# meshed literally, see MAX_WORLD_HALF below).
ENVELOPE_HALF = 50_000.0  # cm (500 m)

# outerb/innerb (FLUKA's own black-hole world boundary) are clamped to this
# half-extent instead of their literal +-3e8/2e8 cm size, which is FLUKA's
# convention for "effectively infinite" and not meaningful to mesh/render.
MAX_WORLD_HALF = ENVELOPE_HALF * 1.2


def _rotation_from_z_to(target: np.ndarray) -> np.ndarray:
    """Rotation matrix mapping the local +Z axis onto the unit vector
    `target` (Rodrigues' formula)."""
    z = np.array([0.0, 0.0, 1.0])
    t = target / np.linalg.norm(target)
    v = np.cross(z, t)
    c = float(np.dot(z, t))
    s = np.linalg.norm(v)
    if s < 1e-12:
        return np.eye(3) if c > 0 else np.diag([1.0, -1.0, -1.0])
    vx = np.array(
        [[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]]
    )
    return np.eye(3) + vx + vx @ vx * ((1 - c) / (s * s))


def body_local_transform(body: Body) -> tuple[np.ndarray, np.ndarray]:
    """Returns (rotation[3,3], translation[3]) mapping the GDML primitive
    solid's own local frame (as emitted by gdmlwriter for this body) to
    the coordinates the body's raw FLUKA card is expressed in ('global'
    for non-lattice bodies, 'lattice-local' for the 14 elements placed by
    lattice.build_placements)."""
    if body.kind == "RPP":
        return np.eye(3), body.box_center.copy()
    if body.kind in ("RCC", "TRC"):
        rot = _rotation_from_z_to(body.axis_unit)
        center = body.axis_base + body.axis_unit * (body.axis_length / 2.0)
        return rot, center
    if body.kind in ("XYP", "XZP", "YZP", "PLA"):
        rot = _rotation_from_z_to(body.plane_normal)
        center = body.plane_point - body.plane_normal * ENVELOPE_HALF
        return rot, center
    if body.kind in ("ZCC", "YCC"):
        rot = _rotation_from_z_to(body.cyl_axis)
        cx, cy = body.cyl_center2d
        if body.kind == "ZCC":
            center = np.array([cx, cy, 0.0])
        else:
            center = np.array([cx, 0.0, cy])
        return rot, center
    raise ValueError(f"no local transform defined for body kind {body.kind!r}")


def compose(
    outer: tuple[np.ndarray, np.ndarray], inner: tuple[np.ndarray, np.ndarray]
) -> tuple[np.ndarray, np.ndarray]:
    """outer applied after inner: global = outer.R @ (inner applied point) + outer.t"""
    r_o, t_o = outer
    r_i, t_i = inner
    return r_o @ r_i, r_o @ t_i + t_o


def relative_transform(
    first: tuple[np.ndarray, np.ndarray], second: tuple[np.ndarray, np.ndarray]
) -> tuple[np.ndarray, np.ndarray]:
    """Transform of `second` expressed in `first`'s local frame -- what
    GDML boolean solids need for their <second/> child's position/rotation."""
    r_f, t_f = first
    r_s, t_s = second
    r_f_inv = r_f.T  # rotation matrices are orthonormal
    return r_f_inv @ r_s, r_f_inv @ (t_s - t_f)


def _matrix2tbxyz(matrix: np.ndarray) -> np.ndarray:
    """Ported verbatim (formula only, no new dependency) from
    pyg4ometry.transformation.matrix2tbxyz: Tait-Bryan x->y->z angles
    (radians) for a rotation matrix. Kept as a direct port rather than an
    independent re-derivation because an earlier from-scratch attempt at
    this exact function was wrong (silently, until caught by a numeric
    round-trip test) -- see docs/fluka_to_geant4_mapping.md."""
    a12, a13 = matrix[0, 1], matrix[0, 2]
    a21, a31, a32, a33 = matrix[1, 0], matrix[2, 0], matrix[2, 1], matrix[2, 2]
    a31c = min(1.0, max(-1.0, a31))
    if abs(a31c) != 1:
        x = np.arctan2(a32, a33)
        y = np.arcsin(-a31c)
        z = np.arctan2(a21, matrix[0, 0])
    elif a31c == -1:
        y = np.pi / 2.0
        z = 0.0
        x = np.arctan2(a12, a13) + z
    else:
        y = -np.pi / 2.0
        z = 0.0
        x = np.arctan2(-a12, -a13) - z
    return np.array([x, y, z])


def matrix_to_gdml_tbxyz_deg(r: np.ndarray) -> tuple[float, float, float]:
    """Converts a local->mother rotation matrix `r` into the (x, y, z)
    degrees a GDML <rotation> tag needs to reproduce it.

    GDML/Geant4's <rotation> is a *passive* (frame) rotation, the inverse
    sense from the active local->mother matrices used throughout this
    converter; empirically confirmed (not just per the docstrings, which
    call this out but were verified numerically here rather than trusted
    blindly) against pyg4ometry's own paired matrix2tbxyz/tbxyz2matrix/
    reverse functions: tbxyz2matrix(matrix_to_gdml_tbxyz_deg(R)) reproduces
    R.T, not R. So: transpose first, then decode -- see
    docs/fluka_to_geant4_mapping.md for the verification."""
    x, y, z = _matrix2tbxyz(r.T)
    deg = 180.0 / np.pi
    return x * deg, y * deg, z * deg
