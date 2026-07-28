"""Geometry validation via analytic point-containment + Monte Carlo
sampling, rather than mesh-based CSG boolean overlap checking.

This is a deliberate choice, not a fallback: constructing a full
triangulated CSG mesh for every one of the ~360 regions here (many built
from half-space cuts represented as huge boxes, i.e. lots of near-coplanar
faces) is exactly the case mesh-boolean libraries (VTK's
vtkBooleanOperationPolyDataFilter included) are least numerically robust
for. Point-sampling containment is simple closed-form geometry per body
type, has no such failure mode, and is the same technique Geant4's own
G4PVPlacement::CheckOverlaps uses internally -- so this checker is testing
the geometry the same way the eventual Geant4 load will.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .bodies import Body
from .geomxform import ENVELOPE_HALF, MAX_WORLD_HALF
from .lattice import Placement
from .regions import Region


def _to_body_local(point: np.ndarray, body: Body, placements: dict[str, Placement]) -> np.ndarray:
    """Undoes the LATTICE placement (if any) so containment tests can
    always use the body's own raw (pre-placement) FLUKA card fields."""
    if body.name in placements:
        p = placements[body.name]
        return p.rotation.T @ (point - p.translation)
    return point


def body_contains(body: Body, point_global: np.ndarray, placements: dict[str, Placement]) -> bool:
    p = _to_body_local(point_global, body, placements)

    if body.kind == "RPP":
        d = np.abs(p - body.box_center)
        return bool(np.all(d <= body.box_half))

    if body.kind in ("RCC", "TRC"):
        rel = p - body.axis_base
        z = float(np.dot(rel, body.axis_unit))
        if z < 0 or z > body.axis_length:
            return False
        radial = rel - z * body.axis_unit
        rho = float(np.linalg.norm(radial))
        r_at_z = body.r1 + (body.r2 - body.r1) * (z / body.axis_length if body.axis_length else 0)
        return rho <= r_at_z

    if body.kind in ("XYP", "XZP", "YZP", "PLA"):
        return bool(np.dot(p - body.plane_point, body.plane_normal) <= 0)

    if body.kind in ("ZCC", "YCC"):
        cx, cy = body.cyl_center2d
        if body.kind == "ZCC":
            rho = np.hypot(p[0] - cx, p[1] - cy)
        else:
            rho = np.hypot(p[0] - cx, p[2] - cy)
        return bool(rho <= body.cyl_radius)

    raise ValueError(f"no containment test for body kind {body.kind!r}")


def region_contains(
    region: Region, point: np.ndarray, bodies: dict[str, Body], placements: dict[str, Placement]
) -> bool:
    for zone in region.zones:
        ok = True
        for sign, bname in zone:
            inside = body_contains(bodies[bname], point, placements)
            if (sign == "+") != inside:
                ok = False
                break
        if ok:
            return True
    return False


def _body_aabb(body: Body, placements: dict[str, Placement]) -> tuple[np.ndarray, np.ndarray]:
    """Conservative (over-approximate for curved/infinite shapes) AABB in
    the GLOBAL frame, accounting for LATTICE placement if applicable."""
    if body.kind == "RPP":
        lo, hi = body.box_center - body.box_half, body.box_center + body.box_half
    elif body.kind in ("RCC", "TRC"):
        p0 = body.axis_base
        p1 = body.axis_base + body.axis_unit * body.axis_length
        r = max(body.r1, body.r2)
        lo = np.minimum(p0, p1) - r
        hi = np.maximum(p0, p1) + r
    elif body.kind in ("XYP", "XZP", "YZP", "PLA"):
        lo = body.plane_point - ENVELOPE_HALF
        hi = body.plane_point + ENVELOPE_HALF
    elif body.kind in ("ZCC", "YCC"):
        cx, cy = body.cyl_center2d
        r = body.cyl_radius
        if body.kind == "ZCC":
            lo = np.array([cx - r, cy - r, -ENVELOPE_HALF])
            hi = np.array([cx + r, cy + r, ENVELOPE_HALF])
        else:
            lo = np.array([cx - r, -ENVELOPE_HALF, cy - r])
            hi = np.array([cx + r, ENVELOPE_HALF, cy + r])
    else:
        raise ValueError(f"no AABB for body kind {body.kind!r}")

    if body.name in placements:
        p = placements[body.name]
        corners = np.array(
            [[lo[0], lo[1], lo[2]], [hi[0], hi[1], hi[2]], [lo[0], lo[1], hi[2]],
             [lo[0], hi[1], lo[2]], [hi[0], lo[1], lo[2]], [lo[0], hi[1], hi[2]],
             [hi[0], lo[1], hi[2]], [hi[0], hi[1], lo[2]]]
        )
        transformed = (p.rotation @ corners.T).T + p.translation
        lo, hi = transformed.min(axis=0), transformed.max(axis=0)
    lo = np.maximum(lo, -MAX_WORLD_HALF)
    hi = np.minimum(hi, MAX_WORLD_HALF)
    return lo, hi


def region_aabb(
    region: Region, bodies: dict[str, Body], placements: dict[str, Placement]
) -> tuple[np.ndarray, np.ndarray]:
    zone_boxes = []
    for zone in region.zones:
        los = [_body_aabb(bodies[bname], placements)[0] for _, bname in zone]
        his = [_body_aabb(bodies[bname], placements)[1] for _, bname in zone]
        zone_boxes.append((np.maximum.reduce(los), np.minimum.reduce(his)))
    los = np.array([b[0] for b in zone_boxes])
    his = np.array([b[1] for b in zone_boxes])
    return los.min(axis=0), his.max(axis=0)


@dataclass
class OverlapFinding:
    region_a: str
    region_b: str
    sample_fraction: float
    aabb_overlap_volume_cm3: float


def check_overlaps(
    region_names: list[str],
    regions: dict[str, Region],
    bodies: dict[str, Body],
    placements: dict[str, Placement],
    samples_per_pair: int = 300,
    fraction_threshold: float = 0.02,
    rng: np.random.Generator | None = None,
) -> list[OverlapFinding]:
    rng = rng or np.random.default_rng(0)
    aabbs = {n: region_aabb(regions[n], bodies, placements) for n in region_names}

    findings: list[OverlapFinding] = []
    n = len(region_names)
    for i in range(n):
        name_a = region_names[i]
        lo_a, hi_a = aabbs[name_a]
        for j in range(i + 1, n):
            name_b = region_names[j]
            lo_b, hi_b = aabbs[name_b]
            lo = np.maximum(lo_a, lo_b)
            hi = np.minimum(hi_a, hi_b)
            if np.any(lo >= hi):
                continue  # AABBs don't overlap -> regions can't overlap

            pts = rng.uniform(lo, hi, size=(samples_per_pair, 3))
            region_a = regions[name_a]
            region_b = regions[name_b]
            count = 0
            for pt in pts:
                if region_contains(region_a, pt, bodies, placements) and region_contains(
                    region_b, pt, bodies, placements
                ):
                    count += 1
            frac = count / samples_per_pair
            if frac >= fraction_threshold:
                vol = float(np.prod(hi - lo))
                findings.append(OverlapFinding(name_a, name_b, frac, vol * frac))
    return findings
