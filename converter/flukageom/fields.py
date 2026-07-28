"""Accelerator-style MGNFIELD cards -> the fields.json sidecar.

GDML has no concept of a magnetic field, so this information can't live in
the GDML output at all; it's exported separately for whatever code (in
G4targetpractice or a thin adapter) builds G4FieldManager objects once the
GDML has been loaded and the logical volume tree exists.

Card shape (FREE/comma format, e.g.):
    MGNFIELD  , 8.0612293376547, IB201____2, 0.0, IB201, , 0.0, DIPOLE
Field 2 = strength, field 3 = orientation-reference ROT-DEFI SDUM (NOT
resolved further by this converter -- see docs), field 5 = the region the
field applies to, field 8 (SDUM) = field kind (DIPOLE/QUAD/SOL).
"""
from __future__ import annotations

from dataclasses import dataclass

from .cards import RawLine


@dataclass
class FieldAssignment:
    region: str
    kind: str
    strength: float
    orientation_ref: str
    lineno: int


def parse_mgnfield(tail: list[tuple[str, RawLine]]) -> list[FieldAssignment]:
    out = []
    for mode, rl in tail:
        if mode != "free":
            continue
        first = rl.text.split(",")[0].strip()
        if first != "MGNFIELD":
            continue
        fields = [f.strip() for f in rl.text.split(",")]
        if len(fields) != 8:
            continue  # the pre-GEOBEGIN generic MGNFIELD cards use a
            # different (non-comma, differently-shaped) layout and are
            # physics defaults, not per-magnet assignments -- skip here
        _, strength, orient_ref, _blank1, region, _blank2, _blank3, kind = fields
        out.append(
            FieldAssignment(
                region=region,
                kind=kind,
                strength=float(strength),
                orientation_ref=orient_ref,
                lineno=rl.lineno,
            )
        )
    return out
