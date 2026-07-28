from flukageom.cards import RawLine
from flukageom.materials import parse_materials_tail, resolve_material


def _tail(lines, mode="fixed"):
    return [(mode, RawLine(i + 1, t)) for i, t in enumerate(lines)]


def test_material_card_fixed_columns():
    # verbatim from source line 3928
    mats, comps, assigns = parse_materials_tail(
        _tail(["MATERIAL          1.           0.0000837                              H_1.9K"])
    )
    m = mats["H_1.9K"]
    assert m.z == 1.0
    assert m.a is None
    assert m.density == 8.37e-05


def test_compound_accumulates_across_repeated_cards():
    # verbatim from source lines 4316-4318: density card + two COMPOUND
    # cards for the same material name (fixed-format 10-column pairs)
    mats, comps, assigns = parse_materials_tail(
        _tail(
            [
                "MATERIAL                             2.4                              MOLASSES",
                "COMPOUND       -.294   SILICON   -0.5396    OXYGEN   -0.1224   CALCIUMMOLASSES",
                "COMPOUND     -0.0073  HYDROGEN   -0.0367    CARBON                    MOLASSES",
            ]
        )
    )
    c = comps["MOLASSES"]
    assert len(c.components) == 5
    assert ("SILICON" in [r for _, r in c.components])
    rm = resolve_material("MOLASSES", mats, comps)
    assert rm.density == 2.4
    assert abs(sum(w for _, w in rm.element_fractions) - 1.0) < 1e-9


def test_dash_prefixed_compound_reference_is_a_material_not_a_negative_element():
    # verbatim from source lines 4707-4708: a compound built from two
    # other materials, each referenced with a leading '-' on the *name*
    # (distinct from the sign already on the fraction field before it)
    mats, comps, assigns = parse_materials_tail(
        _tail(
            [
                "MATERIAL                          6.5789                              NbTi.w1",
                "COMPOUND         -1.   -NbTi.1     -1.75      -PVA                    NbTi.w1",
            ]
        )
    )
    c = comps["NbTi.w1"]
    assert c.components == [(-1.0, "NbTi.1"), (-1.75, "PVA")]


def test_assignma_fixed_columns():
    # verbatim from source lines 3855-3857
    mats, comps, assigns = parse_materials_tail(
        _tail(
            [
                "ASSIGNMA    BLCKHOLE    OUTERr",
                "ASSIGNMA        GOLD     PARKr",
            ]
        )
    )
    assert assigns[0].material == "BLCKHOLE"
    assert assigns[0].region_from == "OUTERr"
    assert assigns[0].region_to is None
    assert assigns[1].material == "GOLD"
