from pathlib import Path

import numpy as np
import pytest

from flukageom.cards import FlukaInput
from flukageom.bodies import parse_bodies
from flukageom.regions import parse_regions, referenced_body_names
from flukageom.lattice import (
    LATTICE_ELEMENT_NAMES,
    build_placements,
    parse_lattice_tags,
    parse_rotdefi,
)
from flukageom import convert

SOURCE_INP = (
    Path(__file__).resolve().parents[3]
    / "daniele-bib"
    / "mucoll-mdi-simulation-lattice-0.8"
    / "fluka_inputs"
    / "lattice_v_0p8_EU_BIB_.inp"
)

pytestmark = pytest.mark.skipif(
    not SOURCE_INP.exists(), reason="source FLUKA .inp not present in this checkout"
)


@pytest.fixture(scope="module")
def parsed():
    return convert.load(str(SOURCE_INP))


def test_all_body_references_resolve(parsed):
    missing = referenced_body_names(parsed["regions"]) - set(parsed["bodies"].keys())
    assert missing == set()


def test_body_and_region_counts_in_expected_range(parsed):
    # loose bounds, not exact counts: guards against a parser regression
    # silently dropping a large chunk of the geometry, not a precise
    # oracle (see docs/fluka_to_geant4_mapping.md for the exact tallies
    # recorded at conversion time)
    assert 380 <= len(parsed["bodies"]) <= 420
    assert 340 <= len(parsed["regions"]) <= 370


def test_ip100_placement_is_pure_translation_and_matches_flair_annotation():
    # IP100 has exactly one ROT-DEFI card (WHAT2=WHAT3=0, i.e. pure
    # translation) -- ground truth cross-checked against the flair
    # '$start_translat 0.0 -3000.0 8500.0' annotation immediately
    # preceding IP100's body definition in the source file.
    fi = FlukaInput(str(SOURCE_INP))
    tail = fi.tail_cards_by_format()
    rotdefi = parse_rotdefi(tail)
    lattice_names = parse_lattice_tags(fi.lattice_lines)
    placements = build_placements(rotdefi, lattice_names)

    p = placements["IP100"]
    np.testing.assert_allclose(p.translation, [0.0, -3000.0, 8500.0])
    np.testing.assert_allclose(p.rotation, np.eye(3), atol=1e-12)


def test_all_fourteen_lattice_elements_placed():
    fi = FlukaInput(str(SOURCE_INP))
    tail = fi.tail_cards_by_format()
    rotdefi = parse_rotdefi(tail)
    lattice_names = parse_lattice_tags(fi.lattice_lines)
    assert sorted(lattice_names) == sorted(LATTICE_ELEMENT_NAMES)
    placements = build_placements(rotdefi, lattice_names)
    assert set(placements.keys()) == set(LATTICE_ELEMENT_NAMES)
    for p in placements.values():
        # every rotation must be a proper rotation matrix
        np.testing.assert_allclose(p.rotation @ p.rotation.T, np.eye(3), atol=1e-9)
        assert np.isclose(np.linalg.det(p.rotation), 1.0, atol=1e-9)


def test_full_conversion_places_every_region(parsed, tmp_path):
    region_names = list(parsed["regions"].keys())
    summary = convert.build_gdml(
        parsed, region_names, tmp_path / "out.gdml", tmp_path / "out.fields.json"
    )
    assert summary["placed"] == len(region_names)
    assert summary["skipped"] == []
