"""Assembles parsed bodies/regions/materials/lattice placements into a GDML
document, written directly via xml.etree -- pyg4ometry's own GDML/Geant4
backend needs its compiled CGAL/OpenCASCADE extensions (for mesh boolean
ops), which can't load in this environment, so the XML is written by hand
here. The rotation-matrix -> GDML-angle conversion (matrix_to_gdml_tbxyz_deg
in geomxform.py) *is* ported from pyg4ometry.transformation, since that
conversion has a well-known non-obvious transpose convention -- see
docs/fluka_to_geant4_mapping.md.

GDML solids are pure shapes in their own local frame; there is no
per-solid "position" field outside of a <physvol> or a boolean solid's
<first/second> children. So each body's shape is emitted once (its own
canonical local frame, from geomxform.body_local_transform), and every
zone/region boolean is built by picking one term as the reference frame
and expressing every other term's transform relative to it (see
geomxform.relative_transform) -- this is the standard way to build CSG
trees in GDML/Geant4 when every component solid has an independent global
placement.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass

import numpy as np

from .bodies import Body
from .geomxform import (
    MAX_WORLD_HALF,
    ENVELOPE_HALF,
    body_local_transform,
    compose,
    matrix_to_gdml_tbxyz_deg,
    relative_transform,
)
from .lattice import Placement
from .materials import ResolvedMaterial
from .regions import Region

Transform = tuple[np.ndarray, np.ndarray]


@dataclass
class GdmlModel:
    tree: ET.ElementTree
    solids: ET.Element
    structure: ET.Element
    materials_el: ET.Element
    define: ET.Element


def new_model() -> GdmlModel:
    gdml = ET.Element("gdml")
    define = ET.SubElement(gdml, "define")
    materials_el = ET.SubElement(gdml, "materials")
    solids = ET.SubElement(gdml, "solids")
    structure = ET.SubElement(gdml, "structure")
    return GdmlModel(ET.ElementTree(gdml), solids, structure, materials_el, define)


# ---------------------------------------------------------------- solids --


def _clamp_rpp_half(half: np.ndarray) -> np.ndarray:
    return np.minimum(half, MAX_WORLD_HALF)


def emit_solid(model: GdmlModel, body: Body) -> str:
    """Emits the GDML solid for `body` (idempotent) and returns its name."""
    sname = f"sol_{body.name}"
    if model.solids.find(f"*[@name='{sname}']") is not None:
        return sname

    if body.kind == "RPP":
        half = _clamp_rpp_half(body.box_half)
        ET.SubElement(
            model.solids,
            "box",
            name=sname,
            x=str(2 * half[0]),
            y=str(2 * half[1]),
            z=str(2 * half[2]),
            lunit="cm",
        )
    elif body.kind == "RCC":
        ET.SubElement(
            model.solids,
            "tube",
            name=sname,
            rmin="0",
            rmax=str(body.r1),
            z=str(body.axis_length),
            deltaphi="360",
            aunit="deg",
            lunit="cm",
        )
    elif body.kind == "TRC":
        ET.SubElement(
            model.solids,
            "cone",
            name=sname,
            rmin1="0",
            rmax1=str(body.r1),
            rmin2="0",
            rmax2=str(body.r2),
            z=str(body.axis_length),
            deltaphi="360",
            aunit="deg",
            lunit="cm",
        )
    elif body.kind in ("XYP", "XZP", "YZP", "PLA"):
        ET.SubElement(
            model.solids,
            "box",
            name=sname,
            x=str(2 * ENVELOPE_HALF),
            y=str(2 * ENVELOPE_HALF),
            z=str(2 * ENVELOPE_HALF),
            lunit="cm",
        )
    elif body.kind in ("ZCC", "YCC"):
        ET.SubElement(
            model.solids,
            "tube",
            name=sname,
            rmin="0",
            rmax=str(body.cyl_radius),
            z=str(2 * ENVELOPE_HALF),
            deltaphi="360",
            aunit="deg",
            lunit="cm",
        )
    else:
        raise ValueError(f"no GDML solid mapping for body kind {body.kind!r}")
    return sname


# --------------------------------------------------------------- helpers --


def global_body_transform(
    body: Body, placements: dict[str, Placement]
) -> Transform:
    local = body_local_transform(body)
    if body.name in placements:
        p = placements[body.name]
        local = compose((p.rotation, p.translation), local)
    return local


def _pos_rot_xml(parent: ET.Element, tag_first: str, rel: Transform, idx: str) -> None:
    r, t = rel
    x, y, z = matrix_to_gdml_tbxyz_deg(r)
    ET.SubElement(
        parent,
        "position",
        name=f"pos_{idx}",
        x=str(t[0]),
        y=str(t[1]),
        z=str(t[2]),
        unit="cm",
    )
    ET.SubElement(
        parent,
        "rotation",
        name=f"rot_{idx}",
        x=str(x),
        y=str(y),
        z=str(z),
        unit="deg",
    )


_uid = [0]


def _next_uid() -> str:
    _uid[0] += 1
    return str(_uid[0])


def build_zone_solid(
    model: GdmlModel,
    zone: list[tuple[str, str]],
    bodies: dict[str, Body],
    placements: dict[str, Placement],
) -> tuple[str, Transform]:
    """zone = [(sign, body_name), ...]. Every zone needs at least one '+'
    term to define a bounded base solid (subtracting from an unbounded
    universe isn't representable); that '+' term need not be the first
    *listed* term (some zones list a '-' term before a later '+' one --
    since intersection/subtraction order doesn't change the resulting
    solid, the first '+' term found anywhere is used as the base and
    every other term, of either sign, applied on top in list order)."""
    plus_idx = next((i for i, (s, _) in enumerate(zone) if s == "+"), None)
    if plus_idx is None:
        raise ValueError(f"zone has no '+' term to use as a base solid: {zone!r}")
    _, name0 = zone[plus_idx]
    rest = zone[:plus_idx] + zone[plus_idx + 1 :]

    base_body = bodies[name0]
    base_solid = emit_solid(model, base_body)
    base_transform = global_body_transform(base_body, placements)
    current_name = base_solid
    current_ref = base_transform

    for sign, bname in rest:
        body = bodies[bname]
        solid = emit_solid(model, body)
        gxf = global_body_transform(body, placements)
        rel = relative_transform(current_ref, gxf)
        tag = "intersection" if sign == "+" else "subtraction"
        uid = _next_uid()
        newname = f"z_{uid}"
        el = ET.SubElement(model.solids, tag, name=newname)
        ET.SubElement(el, "first", ref=current_name)
        second = ET.SubElement(el, "second", ref=solid)
        _pos_rot_xml(el, "second", rel, uid)
        current_name = newname
        # current_ref (the boolean's own effective frame) stays == base_transform

    return current_name, current_ref


def build_region_solid(
    model: GdmlModel,
    region: Region,
    bodies: dict[str, Body],
    placements: dict[str, Placement],
) -> tuple[str, Transform]:
    zone_solids = [
        build_zone_solid(model, zone, bodies, placements) for zone in region.zones
    ]
    name0, ref0 = zone_solids[0]
    current_name, current_ref = name0, ref0
    for name_i, ref_i in zone_solids[1:]:
        rel = relative_transform(current_ref, ref_i)
        uid = _next_uid()
        newname = f"r_{uid}"
        el = ET.SubElement(model.solids, "union", name=newname)
        ET.SubElement(el, "first", ref=current_name)
        second = ET.SubElement(el, "second", ref=name_i)
        _pos_rot_xml(el, "second", rel, uid)
        current_name = newname
        # keep current_ref == ref0 (first zone's frame is the region's frame)
    return current_name, ref0


# ------------------------------------------------------------- materials --


def emit_material(model: GdmlModel, mat: ResolvedMaterial) -> str:
    mname = f"mat_{mat.name}"
    if model.materials_el.find(f"*[@name='{mname}']") is not None:
        return mname
    el = ET.SubElement(
        model.materials_el,
        "material",
        name=mname,
        state="solid",
    )
    ET.SubElement(el, "D", value=str(mat.density), unit="g/cm3")
    for symbol, frac in mat.element_fractions:
        elref = f"elem_{symbol}"
        ET.SubElement(el, "fraction", ref=elref, n=str(frac))
    return mname


def emit_element_stubs(model: GdmlModel, symbols: set[str], elements_table) -> None:
    by_symbol = {sym: (sym, z, a) for sym, z, a in elements_table.values()}
    for sym in sorted(symbols):
        name = f"elem_{sym}"
        if model.materials_el.find(f"*[@name='{name}']") is not None:
            continue
        _, z, a = by_symbol[sym]
        el = ET.SubElement(model.materials_el, "element", name=name, formula=sym, Z=str(z))
        ET.SubElement(el, "atom", value=str(a), unit="g/mole")


def emit_special_material(model: GdmlModel, name: str) -> str:
    """VACUUM/BLCKHOLE are FLUKA built-ins with no real composition; both
    map to a trivial low-density placeholder (BLCKHOLE is FLUKA's
    "absorb everything, outside the modelled world" boundary material and
    is not expected to be physically sampled)."""
    mname = f"mat_{name}"
    if model.materials_el.find(f"*[@name='{mname}']") is not None:
        return mname
    el = ET.SubElement(model.materials_el, "material", name=mname, state="gas")
    ET.SubElement(el, "D", value="1e-25", unit="g/cm3")
    ET.SubElement(el, "fraction", ref="elem_H", n="1.0")
    return mname
