# g4_neutrinocomparison

Converts the FLUKA combinatorial-geometry model of the Muon Collider MDI
region (nozzle + ~13 IR magnets, from
`daniele-bib/mucoll-mdi-simulation-lattice-0.8`) into GDML, for eventual use
studying neutrino interactions with the beamline in Geant4 via
[G4targetpractice](docs/g4targetpractice_integration.md).

**Status: geometry conversion done and self-validated; not yet loaded into a
real Geant4/G4targetpractice build (unavailable in the environment this was
built in) — see [`output/validation_report.md`](output/validation_report.md)
before trusting the geometry for physics.**

## What's here

- `converter/` — the FLUKA `.inp` → GDML Python converter (`flukageom/`) and
  its test suite.
- `output/` — the generated GDML, the magnetic-field sidecar (GDML has no
  field concept), and the validation report.
- `docs/` — how the FLUKA→GDML mapping decisions were made (including a
  couple of hand-derived hypotheses that turned out to be wrong and how that
  was caught), and the G4targetpractice handoff contract.

## Quickstart

```bash
cd converter
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python3 -m pytest tests/ -q

python3 -m flukageom.convert \
  ../../daniele-bib/mucoll-mdi-simulation-lattice-0.8/fluka_inputs/lattice_v_0p8_EU_BIB_.inp \
  --stage stage3 \
  --out-gdml ../output/mucoll_mdi_lattice_v0p8.gdml \
  --out-fields ../output/mucoll_mdi_lattice_v0p8.fields.json
```

`--stage stage2` builds everything except the 14 `LATTICE`-placed magnet/IP
envelopes, if you want to sanity-check the static geometry on its own.

## Why this isn't just `pyg4ometry`

pyg4ometry can do this whole job (FLUKA parsing + GDML writing) — but its
compiled CGAL/OpenCASCADE extensions couldn't be made to load in the
environment this was developed in (no Homebrew; see
[`docs/fluka_to_geant4_mapping.md`](docs/fluka_to_geant4_mapping.md) for the
detail). This converter writes its own GDML XML, but does delegate the one
part that turned out to have real, easy-to-get-wrong, non-obvious semantics —
decoding FLUKA's `ROT-DEFI`/`LATTICE` cards and encoding GDML rotation
angles — to pyg4ometry's own pure-Python math rather than re-deriving it by
hand. **On a machine with a working full pyg4ometry install, most of the
custom parsing here is redundant** — this exists because that install wasn't
available, not because it's the recommended long-term approach.

## Known caveats before using this for physics

See [`output/validation_report.md`](output/validation_report.md) in full;
headline points:

- All 357 FLUKA regions convert and every one gets a resolved material — no
  silent drops.
- A point-sampling overlap check (same technique as
  `G4PVPlacement::CheckOverlaps`) found real overlaps: a cluster of legacy
  "v8"-named placeholder magnet regions that appear to be superseded/dead
  geometry coincident with the nozzle, and 5 pairs among the actively-placed
  magnets (including all 3 mirrored "d"-suffix pairs) worth a visual
  cross-check before trusting the geometry.
- Primary generation (muon decay-in-flight → neutrinos) and the neutrino
  interaction physics itself are out of scope here — that's
  G4targetpractice's job, per [`docs/g4targetpractice_integration.md`](docs/g4targetpractice_integration.md).
