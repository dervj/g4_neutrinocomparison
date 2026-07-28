import numpy as np

from flukageom.cards import RawLine
from flukageom.bodies import parse_bodies


def _rl(lines):
    return [RawLine(i + 1, t) for i, t in enumerate(lines)]


def test_rcc_from_source_file_D10_EU24():
    # verbatim from line 265 of the source .inp
    bodies = parse_bodies(_rl(["RCC D10_EU24   0. 0. -595 0. 0. 1190 677.355"]))
    b = bodies["D10_EU24"]
    assert b.kind == "RCC"
    np.testing.assert_allclose(b.axis_base, [0, 0, -595])
    np.testing.assert_allclose(b.axis_unit, [0, 0, 1])
    assert b.axis_length == 1190
    assert b.r1 == b.r2 == 677.355


def test_rpp_classify():
    bodies = parse_bodies(_rl(["RPP cont -1.E8 1.E8 -1500.0 30000.0 -1.E8 1.E8"]))
    b = bodies["cont"]
    np.testing.assert_allclose(b.box_center, [0, 14250, 0])
    np.testing.assert_allclose(b.box_half, [1e8, 15750, 1e8])


def test_xyp_half_space_convention():
    bodies = parse_bodies(_rl(["XYP pLn -100"]))
    b = bodies["pLn"]
    np.testing.assert_allclose(b.plane_point, [0, 0, -100])
    np.testing.assert_allclose(b.plane_normal, [0, 0, 1])


def test_pla_general_plane_from_source_file():
    # verbatim from line 992-993 of the source .inp (a wrapped continuation
    # line -- the trailing float lands on the next line with no marker)
    bodies = parse_bodies(
        _rl(
            [
                "PLA pEARC1a    -2.9000318604E-03 0.0 9.999957949E-01 -9.2800260657E-01 0.0",
                "              -6249.9975891",
            ]
        )
    )
    b = bodies["pEARC1a"]
    assert b.kind == "PLA"
    np.testing.assert_allclose(
        b.plane_point, [-9.2800260657e-01, 0.0, -6249.9975891]
    )


def test_zcc_infinite_cylinder():
    bodies = parse_bodies(_rl(["ZCC BORIN      0.0000 0.0000 17.6"]))
    b = bodies["BORIN"]
    assert b.cyl_center2d == (0.0, 0.0)
    assert b.cyl_radius == 17.6
    np.testing.assert_allclose(b.cyl_axis, [0, 0, 1])


def test_dollar_pragma_lines_are_skipped_not_treated_as_bodies():
    bodies = parse_bodies(
        _rl(
            [
                "$start_translat 0.0 -3000.0 8500.0",
                "RCC IP100      0.0 0.0 -595.0 0.0 0.0 1190.0 677.355",
                "$end_translat",
            ]
        )
    )
    assert list(bodies.keys()) == ["IP100"]
