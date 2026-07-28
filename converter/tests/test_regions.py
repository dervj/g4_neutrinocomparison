from flukageom.cards import RawLine
from flukageom.regions import parse_regions


def _rl(lines):
    return [RawLine(i + 1, t) for i, t in enumerate(lines)]


def test_simple_single_zone_region():
    # verbatim from the source .inp (OUTERr/INNERr/PARKr block)
    regions = parse_regions(_rl(["OUTERr       5 +outerb -innerb"]))
    r = regions["OUTERr"]
    assert r.bitflag == 5
    assert r.zones == [[("+", "outerb"), ("-", "innerb")]]


def test_continuation_without_leading_bar_ANDs_onto_same_zone():
    # verbatim shape of the PARKr / PARKING_region block (lines 1893-1906)
    regions = parse_regions(
        _rl(
            [
                "PARKr       50 +park",
                "              -D10_EU24",
                "               -D1av8",
                "               -F2av8",
            ]
        )
    )
    r = regions["PARKr"]
    assert len(r.zones) == 1
    assert r.zones[0] == [
        ("+", "park"),
        ("-", "D10_EU24"),
        ("-", "D1av8"),
        ("-", "F2av8"),
    ]


def test_multiple_zones_with_leading_bar_continuation():
    # verbatim shape of DET_LAT (lines 1917-1919)
    regions = parse_regions(
        _rl(
            [
                "DET_LAT      5 +D10_EU24 +pLn -LWo1",
                "               | +D10_EU24 -pLn +pRn -LDETto -RDETto -cham_o",
                "               | +D10_EU24 -pRn -RWo1",
            ]
        )
    )
    r = regions["DET_LAT"]
    assert len(r.zones) == 3
    assert r.zones[0] == [("+", "D10_EU24"), ("+", "pLn"), ("-", "LWo1")]
    assert r.zones[2] == [("+", "D10_EU24"), ("-", "pRn"), ("-", "RWo1")]


def test_region_header_line_itself_starting_with_bar():
    # verbatim shape of CENTRAL (line 2186-2187): the leading '|' is on the
    # header line, right after the bitflag, not on a continuation line
    regions = parse_regions(
        _rl(
            [
                "CENTRAL      5 |  +cont     +pSARC1a  +pSIDEc01 -pSIDcc01",
                "               |  +cont     +pEARC1a  -pSARC1a  +cPROTc02 -pSIDcc01 -pSIDcc03",
            ]
        )
    )
    r = regions["CENTRAL"]
    assert len(r.zones) == 2
    assert r.zones[0] == [
        ("+", "cont"),
        ("+", "pSARC1a"),
        ("+", "pSIDEc01"),
        ("-", "pSIDcc01"),
    ]
