"""ROT-DEFI / LATTICE cards -> placement transforms for the 14 lattice-cell
regions (13 magnets + the IP100 nozzle envelope).

How this was figured out (no FLUKA install was available in this
environment -- see docs/fluka_to_geant4_mapping.md for the full trail):

* Every region named in a LATTICE card in this file (checked exhaustively)
  is a trivial single-body region "NAME  bit  +NAME" -- the LATTICE-tagged
  region *is* its own envelope body, so "place this region's solid at each
  transform" captures 100% of what that LATTICE card governs.
* Two independent hand-derived hypotheses for composing a name's ROT-DEFI
  cards (summing every card's WHAT4-6; using only the last card) were both
  tried and both falsified -- they reproduce isolated flair '$start_translat'
  annotations but give a physically nonsensical result overall (every quad
  landing at the same z, impossible for a real beamline lattice).
* Ground truth instead comes from pyg4ometry's own FLUKA parser
  (pyg4ometry.fluka.directive.RotoTranslation/RecursiveRotoTranslation),
  which is real, working, tested code -- inspected directly (its compiled
  CGAL/OpenCASCADE dependencies can't load in this dev environment, but
  the pure-Python transform math has no real dependency on them, see
  _pyg4ometry_bridge.py) and delegated to rather than re-derived by hand.
  Its algorithm: the rotation axis is selected by a *digit of WHAT1*
  (e.g. WHAT1=201's hundreds digit selects Y, not "index roughly 1" ->
  Z as a naive reading would suggest), the rotation combines WHAT2
  (polar) and WHAT3 (azimuth) about that one axis, translation is
  WHAT4-6 applied after the rotation, and every ROT-DEFI card sharing a
  name composes via 4x4 matrix multiplication in file order. This gives
  a sensible, monotonically-spread set of magnet z-positions along the
  beamline -- see docs/fluka_to_geant4_mapping.md for the full 14-element
  comparison table against the two falsified hypotheses.
* A number of ROT-DEFI cards reference SDUM names like 'IB201____2' that
  have no corresponding body anywhere in the file; MGNFIELD cards use
  exactly these names as a field-orientation reference (see fields.py),
  which is why they exist despite not being separate placeable bodies.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import _pyg4ometry_bridge as _bridge
from .cards import RawLine

LATTICE_ELEMENT_NAMES = [
    "IB201",
    "IB102",
    "IB203",
    "IQF204",
    "IQF2A05",
    "IQD107",
    "IQD1A09",
    "IQF1B11",
    "IQF1A13",
    "IQF115",
    "IP100",
    "IQF1d17",
    "IQF1Ad19",
    "IQF1Bd21",
]


@dataclass
class RotDefiCard:
    index: float
    what2: float
    what3: float
    what4: float
    what5: float
    what6: float
    sdum: str
    lineno: int
    order: int  # position among all ROT-DEFI cards, for stable composition order


@dataclass
class TranslatAnnotation:
    x: float
    y: float
    z: float
    lineno: int


@dataclass
class Placement:
    region_name: str
    translation: np.ndarray  # (3,)
    rotation: np.ndarray  # (3,3)


def parse_rotdefi(tail: list[tuple[str, RawLine]]) -> list[RotDefiCard]:
    cards = []
    for order, (mode, rl) in enumerate(tail):
        if mode != "free":
            continue
        if not rl.text.split(",")[0].strip() == "ROT-DEFI":
            continue
        fields = [f.strip() for f in rl.text.split(",")]
        if len(fields) != 8:
            raise ValueError(f"line {rl.lineno}: unexpected ROT-DEFI field count "
                              f"{len(fields)}: {rl.text!r}")
        _, idx, w2, w3, w4, w5, w6, sdum = fields
        cards.append(
            RotDefiCard(
                index=float(idx),
                what2=float(w2),
                what3=float(w3),
                what4=float(w4),
                what5=float(w5),
                what6=float(w6),
                sdum=sdum,
                lineno=rl.lineno,
                order=order,
            )
        )
    return cards


def parse_lattice_tags(lines: list[RawLine]) -> list[str]:
    """Returns the region name from each LATTICE card (its first field;
    all three fields are identical in every LATTICE card in this file)."""
    names = []
    for rl in lines:
        toks = rl.text.split()
        if toks and toks[0] == "LATTICE":
            names.append(toks[1])
    return names


def parse_translat_annotations(raw_lines_text: list[str]) -> list[TranslatAnnotation]:
    """flair '$start_translat x y z' bookkeeping lines, kept only for the
    cross-validation performed in validation_report.md -- these are not
    used by the converter to place anything."""
    out = []
    for i, text in enumerate(raw_lines_text):
        toks = text.split()
        if toks and toks[0] == "$start_translat":
            x, y, z = (float(v) for v in toks[1:4])
            out.append(TranslatAnnotation(x, y, z, i))
    return out


def compose_transform(cards: list[RotDefiCard]) -> tuple[np.ndarray, np.ndarray]:
    """cards must already be filtered to one element's exact SDUM name.

    Delegates to pyg4ometry.fluka.directive.RotoTranslation /
    RecursiveRotoTranslation (see _pyg4ometry_bridge) rather than
    reimplementing FLUKA's ROT-DEFI decoding: the rotation axis is
    selected by a digit of WHAT1 (not by which of WHAT2/WHAT3 is nonzero
    -- e.g. WHAT1=201 selects the Y axis via its hundreds digit, not the
    Z axis a naive reading of "index 1-ish" would suggest), the rotation
    itself combines WHAT2 (polar) and WHAT3 (azimuth) about that one
    axis, and cards sharing a name compose via 4x4 matrix multiplication
    in file order -- not a simple sum, and not "last card wins" (two
    hypotheses that were tried first and both falsified: neither
    reproduces a physically sensible spread of magnet z-positions along
    the beamline; the pyg4ometry-delegated version does, and was checked
    card-by-card against directive.py's source -- see
    docs/fluka_to_geant4_mapping.md for the full trail).
    """
    _card_mod, directive, _trans = _bridge.get_modules()
    ordered = sorted(cards, key=lambda c: c.order)
    rtrans_list = [
        directive.RotoTranslation.fromCard(
            _card_mod.Card(
                "ROT-DEFI", c.index, c.what2, c.what3, c.what4, c.what5, c.what6, c.sdum
            )
        )
        for c in ordered
    ]
    recur = directive.RecursiveRotoTranslation(ordered[0].sdum, rtrans_list)
    m4 = recur.to4DMatrix()
    rotation = m4[:3, :3]
    translation = m4[:3, 3] / 10.0  # pyg4ometry works in mm; this file is in cm
    return translation, rotation


def build_placements(
    rotdefi_cards: list[RotDefiCard], lattice_names: list[str]
) -> dict[str, Placement]:
    placements: dict[str, Placement] = {}
    for name in lattice_names:
        matching = [c for c in rotdefi_cards if c.sdum == name]
        if not matching:
            raise ValueError(
                f"LATTICE region {name!r} has no matching ROT-DEFI cards "
                "(exact SDUM match) -- cannot place it"
            )
        translation, rotation = compose_transform(matching)
        placements[name] = Placement(name, translation, rotation)
    return placements
