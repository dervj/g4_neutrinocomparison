# FLUKA → GDML mapping: decisions, derivations, and confidence levels

Source: `daniele-bib/mucoll-mdi-simulation-lattice-0.8/fluka_inputs/lattice_v_0p8_EU_BIB_.inp`
(Muon Collider MDI region: nozzle + ~13 IR magnets, `LineBuilder`-generated).
Converter: `converter/flukageom/`.

## Why not pyg4ometry end-to-end?

The obvious tool for this job is `pyg4ometry` — it has a real FLUKA parser
(`pyg4ometry.fluka`) and a GDML writer. It was tried first. Its compiled
extensions (`pycgal` for CGAL, `pyoce` for OpenCASCADE) fail to `import` on
this machine: no Homebrew, and the wheels hard-code Homebrew library paths
(`/opt/homebrew/opt/gmp/...`) that don't resolve even with MacPorts' `libgmp`
present at a different path. Building CGAL/OpenCASCADE from source via
MacPorts was judged too slow/heavy for this session (would need `sudo`,
likely 30–60+ minutes). **On a machine with a working Homebrew-based
pyg4ometry install, most of the custom code in `converter/` is unnecessary**
— `pyg4ometry.fluka.Reader` plus `pyg4ometry.convert.fluka2Geant4` would do
this more completely (it even handles overlap-aware LATTICE cell placement).

Given that constraint, this converter does its own FLUKA card parsing and its
own GDML XML writing (`xml.etree`, no CGAL/OpenCASCADE dependency at all).
**One piece is still delegated to pyg4ometry**, not reimplemented: the
ROT-DEFI/LATTICE transform math (see below) and the GDML rotation-angle
encoding, both of which turned out to have genuine, easy-to-get-wrong,
non-obvious conventions. `converter/flukageom/_pyg4ometry_bridge.py` imports
just the pure-Python pieces (`fluka.directive`, `fluka.card`,
`transformation`) by pre-registering inert stub modules for the
compiled-only subpackages in `sys.modules` before importing — those
submodules have no real dependency on the compiled extensions, they just get
pulled in transitively by `pyg4ometry/__init__.py`'s eager imports. On a
machine with a real pyg4ometry install, the bridge's plain `import
pyg4ometry...` path is tried first and the stub trick is never used.

## Body → GDML solid mapping

Only 9 FLUKA body types appear in this file (confirmed exhaustively):

| FLUKA body | Count | GDML solid | Notes |
|---|--:|---|---|
| `RCC` | 108 | `tube` | axis via `Body.axis_unit` (arbitrary direction, not assumed Z-aligned) |
| `ZCC` | 92 | `tube` | infinite cylinder → finite, length = `2*ENVELOPE_HALF` |
| `XYP` | 81 | `box` | infinite half-space → finite box, see below |
| `XZP` | 38 | `box` | ditto |
| `TRC` | 32 | `cone` | truncated cone, arbitrary axis |
| `PLA` | 24 | `box` | general point+normal half-space, **not always axis-aligned** (e.g. `pEARC1a`'s normal ≈ (−0.0029, 0, 0.99998)) |
| `YZP` | 10 | `box` | |
| `RPP` | 6 | `box` | axis-aligned by definition |
| `YCC` | 4 | `tube` | infinite cylinder, Y axis |

Half-space sign convention (standard FLUKA CG, confirmed against how the
source file's own zone expressions read): for a plane through point `P0`
with normal `n`, the **inside**/`+` sense is `(P - P0)·n <= 0`.

Infinite planes/cylinders are turned into finite solids sized to
`ENVELOPE_HALF = 50,000 cm` (500 m) — comfortably beyond the placed
geometry's extent (~110 m max from the lattice placements) without
approaching FLUKA's own `outerb`/`innerb` "black hole" world boundary bodies
(`±3e8`/`±2e8` cm, FLUKA's own convention for "effectively infinite", clamped
to `MAX_WORLD_HALF` rather than meshed literally).

Regions (`+A +B -C | +D ...`) become nested `intersection`/`subtraction`
GDML booleans per zone, unioned across zones — `gdmlwriter.build_region_solid`.
Booleans need each component's transform *relative to* the first term's frame
(`geomxform.relative_transform`); this is the standard way to build a CSG
tree in GDML when every component solid has an independent global placement.

## The ROT-DEFI / LATTICE derivation (the hard part)

14 regions carry a `LATTICE` card (13 magnets + the `IP100` nozzle envelope).
Every one of them, checked exhaustively, is a trivial single-body region
(`NAME  bit  +NAME`) — so "place this region's solid at the LATTICE
transform" captures 100% of what each `LATTICE` card governs.

Two hand-derived hypotheses for combining a name's ROT-DEFI cards were tried
and **both falsified**:

1. Sum every card's `(WHAT4, WHAT5, WHAT6)` as translation. Reproduces
   *none* of the reference values.
2. Use only the numerically-last card's `(WHAT4,5,6)`, treat `WHAT2`/`WHAT3`
   as `Rz`/`Ry` rotation angles on separate cards. This one **matched all 14**
   available flair `$start_translat` cross-check annotations exactly — a
   result that looked solid, until it produced a physically impossible
   geometry: every quadrupole landing at the *same* z-position along a 30 m
   beamline. The `$start_translat` annotations turned out to document a
   different, nested local-frame step, not the final composed placement —
   matching them exactly was a red flag in hindsight, not confirmation.

Ground truth instead came from reading (not running — see above)
`pyg4ometry/fluka/directive.py`'s `RotoTranslation`/`RecursiveRotoTranslation`,
real working code:

- The rotation **axis is selected by a digit of WHAT1** (the "index"), not by
  which of WHAT2/WHAT3 is nonzero: `WHAT1=201` selects axis "y" via its
  hundreds digit (`201 // 100 == 2` → `["z","x","y","z"][2]`), not "the
  index-1-ish thing" a naive reading would suggest.
- The rotation combines WHAT2 (polar) and WHAT3 (azimuth) about that one
  axis; translation (WHAT4–6) is applied after the rotation.
- Every ROT-DEFI card sharing an exact SDUM name composes via 4×4 matrix
  multiplication **in file order** (confirmed by `fluka_registry.py`'s
  `RotoTranslationStore.addRotoTranslation`, which appends same-named cards
  into one `RecursiveRotoTranslation`).

`lattice.compose_transform` builds a `pyg4ometry.fluka.card.Card` per parsed
`RotDefiCard` and calls `RotoTranslation.fromCard` /
`RecursiveRotoTranslation.to4DMatrix()` directly rather than re-deriving the
per-card matrix formula by hand — an earlier attempt at reading that formula
off the source (it has a non-obvious axis-label/matrix-shape mismatch, e.g.
`axis=="x"` uses a Z-rotation-*shaped* matrix) made clear that transcribing
it by eye was a real risk, not a formality.

**Result: this reproduces a physically sensible, monotonically-spread set of
magnet z-positions along the beamline** (e.g. `IB201` at z≈110.7 m down to
`IQF1Bd21` at z≈58.6 m on the mirrored side) — see
`output/validation_report.md` for the full comparison and the residual open
question about the three mirrored-pair overlaps this surfaced.

## GDML `<rotation>` angle encoding

GDML/Geant4's `<rotation>` is a **passive** (frame) rotation — the inverse
sense from the active local→mother matrices this converter builds
everywhere else. This is called out in `pyg4ometry.transformation`'s
docstrings, but was **verified numerically here rather than trusted blindly**
(an earlier from-scratch Euler-decomposition attempt was silently wrong,
caught only by a round-trip test — see git history / the derivation
session). Confirmed via `pyg4ometry.transformation.matrix2tbxyz` /
`tbxyz2matrix` / `reverse`:

```
tbxyz2matrix(matrix2tbxyz(Q)) == Q                    (exact, to fp precision)
tbxyz2matrix(reverse(matrix2tbxyz(Q))) == Q.T         (exact, to fp precision)
```

So: transpose the local→mother rotation, *then* decode to Tait-Bryan x→y→z
angles. `geomxform.matrix_to_gdml_tbxyz_deg` is a direct, attributed port of
`pyg4ometry.transformation.matrix2tbxyz`'s formula (not a new dependency —
it's ~15 lines of closed-form trig, and porting a formula that's already
been round-trip-verified is lower-risk than re-deriving one from scratch
again). `converter/tests/test_geomxform.py` pins this behaviour.

## Materials

`MATERIAL`/`COMPOUND`/`ASSIGNMA` live in FLUKA's "FIXED" (10-column) format
stretch of the file (confirmed empirically by slicing sample lines into
10-char fields and checking they line up with the documented WHAT(1..6)+SDUM
layout); `ROT-DEFI` and the per-magnet `MGNFIELD` cards live in "FREE"
(comma-separated) stretches. `cards.FlukaInput.tail_cards_by_format` tracks
the `FREE`/`FIXED` toggle cards and tags each line accordingly.

`COMPOUND` component names are sometimes prefixed with `-` (e.g. `-NbTi.1`,
`-PVA`) — distinct from the sign already on the fraction field before them.
This marks the reference as pointing to a previously-defined
MATERIAL/COMPOUND rather than a raw element; `materials.py` strips it before
resolving the name. `resolve_material` flattens the resulting
COMPOUND→COMPOUND/MATERIAL→element reference chains into element mass
fractions recursively (FLUKA's mass-vs-atom-fraction sign is collapsed to
mass fraction uniformly — exact for every COMPOUND card in this file,
checked, not a general handler).

A handful of materials are used by name with no `MATERIAL`/`COMPOUND` card
in this file at all: `GOLD`, `COPPER`, `TUNGSTEN`, `BERYLLIU` (raw FLUKA
predefined elements, standard NTP density substituted) and `AIR`, `WATER`,
`POLYSTYR` (FLUKA predefined bulk materials, standard textbook
density/composition substituted) — see `materials.py`'s
`STANDARD_ELEMENT_DENSITY` / `PREDEFINED_BULK` tables.

## What's deliberately out of scope

- Primary generation (muon decay-in-flight → neutrinos), physics list /
  neutrino-physics registration, any Geant4 C++: this belongs to
  G4targetpractice, whose API wasn't available during this work — see
  `docs/g4targetpractice_integration.md`.
- IP100's solenoid field (`MGNCREAT`/`MGNFIELD SOL`, a user-routine-backed
  field map, not a simple scalar) — not exported to `fields.json`.
- `MGNFIELD`'s field-orientation ROT-DEFI reference (e.g. `IB201____2`) is
  recorded but not resolved into an actual vector.
