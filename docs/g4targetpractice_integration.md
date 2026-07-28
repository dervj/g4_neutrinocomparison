# Integrating with G4targetpractice

G4targetpractice's actual API wasn't available while this converter was
built (not public yet). This documents the handoff contract as built —
adjust once the real API is in hand.

## What this repo produces

- `output/mucoll_mdi_lattice_v0p8.gdml` — standard GDML: solids, materials
  (as elements + `<material>` mass-fraction composites), and a `structure`
  with one `<volume>` per FLUKA region, all placed as `<physvol>`s directly
  in a single `world_lv` (flat placement, not a nested containment
  hierarchy — see caveat below).
- `output/mucoll_mdi_lattice_v0p8.fields.json` — sidecar magnetic-field
  data, since GDML has no field concept. Schema:

  ```json
  {
    "assignments": [
      {"region": "IB201", "kind": "DIPOLE", "strength": 8.06122933765,
       "orientation_ref": "IB201____2"}
    ]
  }
  ```

  `region` matches a GDML `<volume name="lv_<region>">`. `kind` is
  `DIPOLE`/`QUAD` (13 magnets) — `SOL` (IP100's solenoid) is **not**
  included, see `docs/fluka_to_geant4_mapping.md`. `strength` is the raw
  FLUKA `MGNFIELD` value, unit/sign convention not independently verified
  against a FLUKA manual in this session. `orientation_ref` names a
  ROT-DEFI transform this converter does not resolve into a field-vector
  direction — a real field-manager implementation needs to do that lookup
  (the raw ROT-DEFI cards are parseable via `lattice.parse_rotdefi`, just
  not turned into a direction vector here).

## Suggested (unverified — no Geant4 available to compile/run this) wiring

```cpp
// Illustrative only. Load the GDML, then for each fields.json entry,
// look up the logical volume by name and attach a field manager.
G4GDMLParser parser;
parser.Read("mucoll_mdi_lattice_v0p8.gdml");

for (auto& fa : LoadFieldAssignments("mucoll_mdi_lattice_v0p8.fields.json")) {
  G4LogicalVolume* lv = FindLogicalVolumeByName("lv_" + fa.region);
  G4MagneticField* field = BuildFieldFromAssignment(fa); // dipole/quad ctor
  auto* fieldMgr = new G4FieldManager(field);
  lv->SetFieldManager(fieldMgr, /*forceToAllDaughters=*/true);
}
```

## Known gaps to close once G4targetpractice's real API is available

1. **Flat placement**: every region is a direct daughter of `world_lv`. If
   G4targetpractice expects a containment hierarchy (mother/daughter nesting
   matching FLUKA's actual region-overlap semantics) rather than flat
   siblings, that's a rewrite of `convert.build_gdml`'s placement loop, not
   the parsing/geometry-math layers underneath it.
2. **Primary generation**: muon decay-in-flight along the lattice → neutrino
   production isn't implemented anywhere in this repo. The FLUKA source's
   own `src/exe_decay_and_scoring/source_linopt_muondec_v0.f` (and the
   trajectory files in `fluka_inputs/run/`) are the reference for how FLUKA
   samples this; a Geant4 primary generator will need an equivalent.
2a. Neutrino interaction physics itself is expected to come from
    G4targetpractice / the recent Geant4 build mentioned when this was
    scoped, not from this repo.
3. **Overlap findings**: `output/validation_report.md` documents real
   region-pair overlaps found by this repo's own point-sampling checker.
   Resolve (or confirm as intentional/legacy) before trusting the geometry
   for a physics study — see that report for specifics and a suggested
   quick fix (drop the "v8"-family legacy regions from the placed set) if
   they turn out to be dead geometry.
