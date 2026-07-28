"""Orchestrator: FLUKA .inp -> GDML + fields.json + validation_report.md.

Two selectable stages (see docs/fluka_to_geant4_mapping.md and the plan
this was built from):
  stage2 -- "static" geometry only: every region except the 14
            LATTICE-tagged magnet/IP envelopes.
  stage3 -- stage2 plus the 14 LATTICE-placed magnet/IP regions.
"""
from __future__ import annotations

import argparse
import json
import sys
import xml.dom.minidom as minidom
from pathlib import Path

from . import gdmlwriter
from .bodies import parse_bodies
from .cards import FlukaInput
from .fields import parse_mgnfield
from .geomxform import ENVELOPE_HALF, matrix_to_gdml_tbxyz_deg
from .lattice import LATTICE_ELEMENT_NAMES, build_placements, parse_lattice_tags, parse_rotdefi
from .materials import ELEMENTS, parse_materials_tail, resolve_material
from .regions import parse_regions


def load(inp_path: str):
    fi = FlukaInput(inp_path)
    bodies = parse_bodies(fi.body_lines)
    regions = parse_regions(fi.region_lines)
    tail = fi.tail_cards_by_format()
    materials, compounds, assignments = parse_materials_tail(tail)
    rotdefi = parse_rotdefi(tail)
    lattice_names = parse_lattice_tags(fi.lattice_lines)
    placements = build_placements(rotdefi, lattice_names)
    field_assignments = parse_mgnfield(tail)
    return {
        "bodies": bodies,
        "regions": regions,
        "materials": materials,
        "compounds": compounds,
        "assignments": assignments,
        "placements": placements,
        "field_assignments": field_assignments,
    }


def region_material_map(regions: dict, assignments: list) -> dict[str, str]:
    """Expands ASSIGNMA region_from..region_to ranges (FLUKA operates on
    the region *definition order* for these, not alphabetical) into a
    flat region_name -> material_name map. Later ASSIGNMA cards win on
    conflict (none observed in this file, but matches FLUKA's own
    last-wins semantics for repeated assignments)."""
    order = list(regions.keys())
    index = {name: i for i, name in enumerate(order)}
    out: dict[str, str] = {}
    for a in assignments:
        if a.region_from not in index:
            continue
        if a.region_to is None:
            out[a.region_from] = a.material
            continue
        if a.region_to not in index:
            continue
        i0, i1 = index[a.region_from], index[a.region_to]
        step = int(a.step) if a.step else 1
        lo, hi = (i0, i1) if i0 <= i1 else (i1, i0)
        for name in order[lo : hi + 1 : step]:
            out[name] = a.material
    return out


def build_gdml(
    model_data: dict, region_names: list[str], out_gdml: Path, out_fields: Path
) -> dict:
    bodies = model_data["bodies"]
    regions = model_data["regions"]
    placements = model_data["placements"]
    materials = model_data["materials"]
    compounds = model_data["compounds"]
    mat_map = region_material_map(regions, model_data["assignments"])

    model = gdmlwriter.new_model()

    used_elements: set[str] = set()
    resolved_cache: dict[str, gdmlwriter.ResolvedMaterial] = {}
    default_material_regions: list[str] = []

    world_name = gdmlwriter.emit_special_material(model, "WORLD_VACUUM")
    used_elements.add("H")

    from xml.etree import ElementTree as ET

    world_solid = "world_box"
    half = ENVELOPE_HALF * 1.3
    ET.SubElement(
        model.solids, "box", name=world_solid,
        x=str(2 * half), y=str(2 * half), z=str(2 * half), lunit="cm",
    )
    world_lv = ET.SubElement(
        model.structure, "volume", name="world_lv"
    )
    ET.SubElement(world_lv, "materialref", ref=world_name)
    ET.SubElement(world_lv, "solidref", ref=world_solid)

    placed = 0
    skipped: list[str] = []
    for rname in region_names:
        region = regions[rname]
        try:
            solid_name, transform = gdmlwriter.build_region_solid(
                model, region, bodies, placements
            )
        except Exception as exc:  # noqa: BLE001
            skipped.append(f"{rname}: {exc}")
            continue

        mat_name = mat_map.get(rname)
        if mat_name is None:
            default_material_regions.append(rname)
            mat_name = "VACUUM"

        if mat_name in ("VACUUM", "BLCKHOLE"):
            gmat = gdmlwriter.emit_special_material(model, mat_name)
            used_elements.add("H")
        else:
            if mat_name not in resolved_cache:
                rm = resolve_material(mat_name, materials, compounds)
                if rm.density is None:
                    raise ValueError(
                        f"material {mat_name!r} (used by region {rname!r}) has "
                        "no density -- add it to MaterialCard data or "
                        "STANDARD_ELEMENT_DENSITY"
                    )
                resolved_cache[mat_name] = rm
            rm = resolved_cache[mat_name]
            gmat = gdmlwriter.emit_material(model, rm)
            used_elements.update(sym for sym, _ in rm.element_fractions)

        lv = ET.SubElement(model.structure, "volume", name=f"lv_{rname}")
        ET.SubElement(lv, "materialref", ref=gmat)
        ET.SubElement(lv, "solidref", ref=solid_name)

        pv = ET.SubElement(world_lv, "physvol", name=f"pv_{rname}")
        ET.SubElement(pv, "volumeref", ref=f"lv_{rname}")
        r, t = transform
        x, y, z = matrix_to_gdml_tbxyz_deg(r)
        ET.SubElement(pv, "position", name=f"pvpos_{rname}", x=str(t[0]), y=str(t[1]), z=str(t[2]), unit="cm")
        ET.SubElement(pv, "rotation", name=f"pvrot_{rname}", x=str(x), y=str(y), z=str(z), unit="deg")
        placed += 1

    gdmlwriter.emit_element_stubs(model, used_elements, ELEMENTS)

    # GDML schema requires <setup> as a top-level sibling of <structure>
    setup = ET.SubElement(model.tree.getroot(), "setup", name="Default", version="1.0")
    ET.SubElement(setup, "world", ref="world_lv")

    out_gdml.parent.mkdir(parents=True, exist_ok=True)
    xml_bytes = ET.tostring(model.tree.getroot(), encoding="unicode")
    pretty = minidom.parseString(xml_bytes).toprettyxml(indent="  ")
    out_gdml.write_text(pretty)

    fields_payload = {
        "note": (
            "GDML has no field concept; this sidecar maps region name -> "
            "field assignment for whatever code builds G4FieldManagers "
            "after loading the GDML. orientation_ref names a ROT-DEFI SDUM "
            "this converter does not resolve further -- see "
            "docs/fluka_to_geant4_mapping.md."
        ),
        "assignments": [
            {
                "region": fa.region,
                "kind": fa.kind,
                "strength": fa.strength,
                "orientation_ref": fa.orientation_ref,
            }
            for fa in model_data["field_assignments"]
        ],
    }
    out_fields.parent.mkdir(parents=True, exist_ok=True)
    out_fields.write_text(json.dumps(fields_payload, indent=2))

    return {
        "placed": placed,
        "skipped": skipped,
        "default_material_regions": default_material_regions,
    }


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("inp_path")
    p.add_argument("--stage", choices=["stage2", "stage3"], default="stage3")
    p.add_argument("--out-gdml", required=True)
    p.add_argument("--out-fields", required=True)
    args = p.parse_args(argv)

    data = load(args.inp_path)
    all_names = list(data["regions"].keys())
    if args.stage == "stage2":
        region_names = [n for n in all_names if n not in LATTICE_ELEMENT_NAMES]
    else:
        region_names = all_names

    summary = build_gdml(data, region_names, Path(args.out_gdml), Path(args.out_fields))
    print(json.dumps(summary, indent=2)[:4000])


if __name__ == "__main__":
    main()
