"""FLUKA region cards -> boolean zone trees.

A region is a union of zones; a zone is an intersection of signed body
references ('+body' = inside body, '-body' = outside body). The source
file's convention (confirmed by inspection, e.g. the DET_LAT/BP_VAC/LW/RW
region block around line 1917 and the PARKING_region block around line
1895):

    NAME   bitflag   +bodyA -bodyB ...       <- first zone of the region
                      -bodyC                  <- (no leading '|') AND'd
                                                  onto the same zone
                    | +bodyD -bodyE ...       <- leading '|' starts a new
                                                  zone, OR'd with the rest

A region-card line is recognised as "NAME <int> ...": a token not starting
with +/-/| followed by a token that parses as an integer.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .cards import RawLine

_TERM_RE = re.compile(r"^([+-])(\S+)$")


@dataclass
class Region:
    name: str
    bitflag: int
    lineno: int
    zones: list[list[tuple[str, str]]] = field(default_factory=list)
    # each zone: list of (sign, body_name), sign in {'+','-'}


def _is_new_region_header(toks: list[str]) -> bool:
    if len(toks) < 2:
        return False
    if toks[0][0] in "+-|":
        return False
    try:
        int(toks[1])
    except ValueError:
        return False
    return True


def _parse_terms(toks: list[str], lineno: int) -> list[tuple[str, str]]:
    terms = []
    for t in toks:
        m = _TERM_RE.match(t)
        if not m:
            raise ValueError(f"line {lineno}: unrecognised region term {t!r}")
        terms.append((m.group(1), m.group(2)))
    return terms


def _split_on_bar(toks: list[str]) -> list[list[str]]:
    """'|' separates zones (OR'd); it may appear as the first token of a
    line (including the region's header line itself, e.g. 'CENTRAL 5 |
    +cont ...' at line 2186) or anywhere within a token stream."""
    segments: list[list[str]] = [[]]
    for t in toks:
        if t == "|":
            segments.append([])
        else:
            segments[-1].append(t)
    return segments


def _apply_zone_tokens(region: Region, toks: list[str], lineno: int) -> None:
    segments = _split_on_bar(toks)
    if segments[0]:
        if not region.zones:
            region.zones.append([])
        region.zones[-1].extend(_parse_terms(segments[0], lineno))
    for seg in segments[1:]:
        region.zones.append(_parse_terms(seg, lineno))


def parse_regions(lines: list[RawLine]) -> dict[str, Region]:
    regions: dict[str, Region] = {}
    current: Region | None = None

    for rl in lines:
        toks = rl.text.split()
        if not toks:
            continue

        if _is_new_region_header(toks):
            name, bit = toks[0], int(toks[1])
            if name in regions:
                raise ValueError(f"line {rl.lineno}: duplicate region {name!r}")
            current = Region(name=name, bitflag=bit, lineno=rl.lineno)
            regions[name] = current
            _apply_zone_tokens(current, toks[2:], rl.lineno)
            continue

        if current is None:
            raise ValueError(
                f"line {rl.lineno}: region continuation before any region "
                f"header: {rl.text!r}"
            )

        _apply_zone_tokens(current, toks, rl.lineno)

    for r in regions.values():
        if any(not z for z in r.zones):
            raise ValueError(f"region {r.name!r} (line {r.lineno}) has an empty zone")

    return regions


def referenced_body_names(regions: dict[str, Region]) -> set[str]:
    names: set[str] = set()
    for r in regions.values():
        for zone in r.zones:
            for _, name in zone:
                names.add(name)
    return names
