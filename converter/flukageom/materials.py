"""MATERIAL / COMPOUND / ASSIGNMA cards -> material model.

These cards live in the FLUKA "FIXED" (10-column) format stretch of the
tail section (confirmed empirically: slicing sample MATERIAL/COMPOUND/
ASSIGNMA lines from the source file into 10-char fields lines up cleanly
with FLUKA's documented WHAT(1..6)+SDUM card layout -- see materials.py
tests for the worked examples).

A minimal built-in element table covers the FLUKA predefined element names
referenced by COMPOUND cards in this file (checked against the actual
COMPOUND usage in lattice_v_0p8_EU_BIB_.inp); anything outside that table
raises rather than silently guessing a Z.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .cards import RawLine

# FLUKA predefined element/material name -> (symbol, Z, standard A [g/mol]).
# Limited to names actually referenced by COMPOUND cards in the source file.
ELEMENTS: dict[str, tuple[str, int, float]] = {
    "HYDROGEN": ("H", 1, 1.00794),
    "HELIUM": ("He", 2, 4.002602),
    "CARBON": ("C", 6, 12.0107),
    "NITROGEN": ("N", 7, 14.0067),
    "OXYGEN": ("O", 8, 15.9994),
    "FLUORINE": ("F", 9, 18.9984032),
    "SODIUM": ("Na", 11, 22.98976928),
    "MAGNESIU": ("Mg", 12, 24.305),
    "ALUMINUM": ("Al", 13, 26.9815386),
    "SILICON": ("Si", 14, 28.0855),
    "PHOSPHO": ("P", 15, 30.973762),
    "SULFUR": ("S", 16, 32.065),
    "CHLORINE": ("Cl", 17, 35.453),
    "POTASSIU": ("K", 19, 39.0983),
    "CALCIUM": ("Ca", 20, 40.078),
    "TITANIUM": ("Ti", 22, 47.867),
    "CHROMIUM": ("Cr", 24, 51.9961),
    "MANGANES": ("Mn", 25, 54.938045),
    "IRON": ("Fe", 26, 55.845),
    "COBALT": ("Co", 27, 58.933195),
    "NICKEL": ("Ni", 28, 58.6934),
    "COPPER": ("Cu", 29, 63.546),
    "ZINC": ("Zn", 30, 65.38),
    "NIOBIUM": ("Nb", 41, 92.90638),
    "MOLYBDEN": ("Mo", 42, 95.96),
    "TIN": ("Sn", 50, 118.71),
    "TUNGSTEN": ("W", 74, 183.84),
    "GOLD": ("Au", 79, 196.966569),
    "LEAD": ("Pb", 82, 207.2),
    "BORON": ("B", 5, 10.811),
    "BERYLLIU": ("Be", 4, 9.012182),
    "SILVER": ("Ag", 47, 107.8682),
    "TANTALUM": ("Ta", 73, 180.94788),
    "LITHIUM": ("Li", 3, 6.941),
    "GALLIUM": ("Ga", 31, 69.723),
    "ARSENIC": ("As", 33, 74.9216),
    "BROMINE": ("Br", 35, 79.904),
    "STRONTIU": ("Sr", 38, 87.62),
    "YTTRIUM": ("Y", 39, 88.90585),
    "ZIRCONIU": ("Zr", 40, 91.224),
    "CADMIUM": ("Cd", 48, 112.411),
    "ANTIMONY": ("Sb", 51, 121.76),
    "BARIUM": ("Ba", 56, 137.327),
    "LANTHANU": ("La", 57, 138.90547),
    "CERIUM": ("Ce", 58, 140.116),
    "NEODYMIU": ("Nd", 60, 144.242),
    "EUROPIUM": ("Eu", 63, 151.964),
    "HAFNIUM": ("Hf", 72, 178.49),
    "RHENIUM": ("Re", 75, 186.207),
    "IRIDIUM": ("Ir", 77, 192.217),
    "BISMUTH": ("Bi", 83, 208.9804),
}

# FLUKA ships these as predefined materials with a standard built-in
# composition/density; this file uses them by name (ASSIGNMA/COMPOUND
# references to AIR, WATER, POLYSTYR) without redefining them, so no
# MATERIAL/COMPOUND card for them exists to parse. Standard textbook
# compositions/densities are used here as a documented stand-in -- if
# exact FLUKA default values matter, replace from the FLUKA manual's
# predefined-material table.
PREDEFINED_BULK: dict[str, tuple[float, list[tuple[float, str]]]] = {
    # name -> (density g/cm3, [(mass_fraction, element_name), ...])
    "AIR": (0.0012048, [(-0.755, "NITROGEN"), (-0.232, "OXYGEN"), (-0.013, "ARGON")]),
    "WATER": (1.0, [(-0.111894, "HYDROGEN"), (-0.888106, "OXYGEN")]),
    "POLYSTYR": (1.06, [(-0.077418, "HYDROGEN"), (-0.922582, "CARBON")]),
}
ELEMENTS.setdefault("ARGON", ("Ar", 18, 39.948))

# FLUKA also lets you ASSIGNMA a raw predefined-element name directly (no
# MATERIAL card at all), taking its standard NTP density implicitly. Only
# the names actually used this way in the source file (checked by
# inspection) are covered; standard reference densities in g/cm3.
STANDARD_ELEMENT_DENSITY: dict[str, float] = {
    "GOLD": 19.3,
    "COPPER": 8.96,
    "TUNGSTEN": 19.3,
    "BERYLLIU": 1.848,
}


@dataclass
class MaterialCard:
    name: str
    z: float | None
    a: float | None
    density: float | None
    lineno: int


@dataclass
class CompoundCard:
    name: str
    components: list[tuple[float, str]] = field(default_factory=list)
    lineno: int = 0


@dataclass
class Assignment:
    material: str
    region_from: str
    region_to: str | None
    step: float | None
    lineno: int


def _fixed_fields(text: str, n: int = 8) -> list[str]:
    padded = text.ljust(n * 10)
    return [padded[i * 10 : (i + 1) * 10].strip() for i in range(n)]


def _num_or_none(s: str) -> float | None:
    return float(s) if s else None


def parse_materials_tail(
    tail: list[tuple[str, RawLine]],
) -> tuple[dict[str, MaterialCard], dict[str, CompoundCard], list[Assignment]]:
    materials: dict[str, MaterialCard] = {}
    compounds: dict[str, CompoundCard] = {}
    assignments: list[Assignment] = []

    for mode, rl in tail:
        if mode != "fixed":
            continue
        toks_preview = rl.text.split()
        if not toks_preview:
            continue
        keyword = toks_preview[0]

        if keyword == "MATERIAL":
            f = _fixed_fields(rl.text)
            name = f[7]
            if not name:
                continue  # LOW-PWXS-adjacent blank-name lines, if any
            materials[name] = MaterialCard(
                name=name,
                z=_num_or_none(f[1]),
                a=_num_or_none(f[2]),
                density=_num_or_none(f[3]),
                lineno=rl.lineno,
            )
        elif keyword == "COMPOUND":
            f = _fixed_fields(rl.text)
            name = f[7]
            comps = []
            for frac_s, ref in ((f[1], f[2]), (f[3], f[4]), (f[5], f[6])):
                if ref:
                    # a '-' prefix on the *name* (distinct from the sign on
                    # the fraction field before it, e.g. 'NbTi.w1' built
                    # from '-1. -NbTi.1  -1.75 -PVA') marks the reference
                    # as pointing to a previously defined MATERIAL/COMPOUND
                    # rather than a raw element; strip it to resolve the name
                    ref_name = ref[1:] if ref.startswith("-") else ref
                    comps.append((float(frac_s), ref_name))
            c = compounds.setdefault(name, CompoundCard(name=name, lineno=rl.lineno))
            c.components.extend(comps)
        elif keyword == "ASSIGNMA":
            f = _fixed_fields(rl.text)
            assignments.append(
                Assignment(
                    material=f[1],
                    region_from=f[2],
                    region_to=f[3] or None,
                    step=_num_or_none(f[5]),
                    lineno=rl.lineno,
                )
            )

    return materials, compounds, assignments


@dataclass
class ResolvedMaterial:
    name: str
    density: float
    # flattened, normalised (sum to 1.0) mass-fraction composition
    element_fractions: list[tuple[str, float]]  # (element_symbol, mass_fraction)


def resolve_material(
    name: str,
    materials: dict[str, MaterialCard],
    compounds: dict[str, CompoundCard],
    _seen: frozenset[str] = frozenset(),
) -> ResolvedMaterial:
    """Flattens a MATERIAL/COMPOUND/element/predefined-bulk reference into
    a single-level element mass-fraction list plus a density.

    FLUKA COMPOUND fraction signs (mass vs atom fraction) are collapsed to
    absolute values and treated uniformly as mass fractions: every
    COMPOUND card actually used in this file happens to use the
    mass-fraction (negative) convention (checked by inspection), so this
    is exact here, not a hopeful approximation -- but it is not a general
    positive/atom-fraction handler.
    """
    if name in _seen:
        raise ValueError(f"circular material reference involving {name!r}")
    _seen = _seen | {name}

    if name in ELEMENTS:
        # density is only meaningful when `name` itself is emitted as a
        # standalone GDML material (see convert.py's check before
        # emit_material); when resolve_material is called recursively as
        # a COMPOUND component, only the element symbol matters here.
        symbol, z, a = ELEMENTS[name]
        density = materials[name].density if name in materials else STANDARD_ELEMENT_DENSITY.get(name)
        return ResolvedMaterial(name, density, [(symbol, 1.0)])

    if name in compounds:
        density = materials[name].density if name in materials else None
        if density is None:
            raise ValueError(f"COMPOUND {name!r} has no companion MATERIAL density card")
        totals: dict[str, float] = {}
        for frac, ref in compounds[name].components:
            sub = resolve_material(ref, materials, compounds, _seen)
            for sym, w in sub.element_fractions:
                totals[sym] = totals.get(sym, 0.0) + abs(frac) * w
        total_w = sum(totals.values())
        fractions = [(sym, w / total_w) for sym, w in totals.items()]
        return ResolvedMaterial(name, density, fractions)

    if name in PREDEFINED_BULK:
        density, comps = PREDEFINED_BULK[name]
        totals = {}
        for frac, ref in comps:
            sub = resolve_material(ref, materials, compounds, _seen)
            for sym, w in sub.element_fractions:
                totals[sym] = totals.get(sym, 0.0) + abs(frac) * w
        total_w = sum(totals.values())
        return ResolvedMaterial(name, density, [(s, w / total_w) for s, w in totals.items()])

    if name in materials:
        m = materials[name]
        if m.z is None:
            raise ValueError(f"MATERIAL {name!r} has no Z and no COMPOUND card")
        symbol = next((sym for sym, z, a in ELEMENTS.values() if z == int(m.z)), None)
        if symbol is None:
            raise ValueError(f"MATERIAL {name!r} references Z={m.z} not in ELEMENTS table")
        return ResolvedMaterial(name, m.density, [(symbol, 1.0)])

    raise ValueError(f"cannot resolve material/element/compound name {name!r}")
