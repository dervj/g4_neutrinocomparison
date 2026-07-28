import textwrap

from flukageom.cards import _strip_preprocessor


def _lines(text):
    return [rl.text for rl in _strip_preprocessor(textwrap.dedent(text).splitlines())]


def test_strips_comments_and_blank_lines():
    out = _lines(
        """
        * a comment
        RPP foo 1 2 3 4 5 6

        """
    )
    assert out == ["RPP foo 1 2 3 4 5 6"]


def test_if_zero_block_is_always_skipped():
    out = _lines(
        """
        KEEP1
        #if 0
        DROP
        #endif
        KEEP2
        """
    )
    assert out == ["KEEP1", "KEEP2"]


def test_named_define_gates_if_block():
    out = _lines(
        """
        #define MU_p
        #if MU_p
        KEEP
        #endif
        #if MU_m
        DROP
        #endif
        """
    )
    assert out == ["KEEP"]


def test_else_branch():
    out = _lines(
        """
        #if 0
        DROP
        #else
        KEEP
        #endif
        """
    )
    assert out == ["KEEP"]


def test_macro_reference_substitution():
    # exact pattern from the source file: '#define D1av8_i 13.04' then a
    # body card referencing '$D1av8_i' (line 464 / 495 in the real .inp)
    out = _lines(
        """
        #define D1av8_i 13.04
        ZCC D1av8in    0.0 0.0 $D1av8_i
        """
    )
    assert out == ["ZCC D1av8in    0.0 0.0 13.04"]


def test_bang_prefixed_define_is_a_comment_not_active():
    out = _lines(
        """
        !#define MU_m
        #if MU_m
        DROP
        #endif
        KEEP
        """
    )
    assert out == ["KEEP"]
