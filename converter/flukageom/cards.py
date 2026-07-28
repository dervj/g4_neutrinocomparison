"""Low-level reader for the FLUKA .inp file: strips comments, resolves the
handful of always-false '#if 0 ... #endif' blocks present in the geometry
section, and slices the file into the sections the rest of the converter
cares about (bodies, regions, post-GEOEND cards).

This is deliberately narrow: it targets exactly the constructs found in
mucoll-mdi-simulation-lattice-0.8/fluka_inputs/lattice_v_0p8_EU_BIB_.inp,
not the full FLUKA input grammar.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_MACRO_REF_RE = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)")


@dataclass
class RawLine:
    lineno: int
    text: str


def _strip_preprocessor(lines: list[str]) -> list[RawLine]:
    """Drop comment lines ('*' in column 1) and resolve '#define'/'#if'/
    '#else'/'#endif' blocks.

    Outside the geometry section this file uses named-flag conditionals
    (e.g. '#if PHYSICS_DECAY') gated by '#define' cards near the top, so a
    real (if simple: no expression evaluation, just "is this name
    defined") preprocessor is needed to skip inactive branches cleanly.
    Inside GEOBEGIN..GEOEND every '#if' is confirmed (by inspection) to be
    the literal always-false '#if 0' -- those are handled as a special
    case of the same mechanism (name '0' is never defined).
    '!#define'/'!#if'-style lines (leading '!') are flair's convention for
    a commented-out directive and are treated as plain comments.
    """
    out: list[RawLine] = []
    defined: set[str] = set()
    values: dict[str, str] = {}  # '#define name value' -> value, for '$name' refs
    # stack of (branch_taken_this_if, currently_active) for nested #if/#endif
    stack: list[tuple[bool, bool]] = []

    def active() -> bool:
        return all(a for _, a in stack)

    def substitute(text: str) -> str:
        return _MACRO_REF_RE.sub(lambda m: values.get(m.group(1), m.group(0)), text)

    for i, raw in enumerate(lines, start=1):
        line = raw.rstrip("\n")
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("*"):
            continue
        if stripped.startswith("!"):
            continue  # flair "commented-out directive" or stray comment
        if stripped.startswith("#define"):
            if active():
                parts = substitute(stripped[len("#define") :]).split(None, 1)
                if parts:
                    defined.add(parts[0])
                    if len(parts) > 1:
                        values[parts[0]] = parts[1].strip()
            continue
        if stripped.startswith("#undef"):
            if active():
                name = stripped[len("#undef") :].strip()
                defined.discard(name)
                values.pop(name, None)
            continue
        if stripped.startswith("#if"):
            cond = stripped[3:].strip()
            is_true = (cond != "0") and (cond in defined)
            stack.append((is_true, active() and is_true))
            continue
        if stripped.startswith("#else"):
            if not stack:
                raise ValueError(f"line {i}: #else with no matching #if")
            taken, _ = stack[-1]
            parent_active = all(a for _, a in stack[:-1])
            stack[-1] = (True, parent_active and not taken)
            continue
        if stripped.startswith("#endif"):
            if not stack:
                raise ValueError(f"line {i}: #endif with no matching #if")
            stack.pop()
            continue
        if stripped.startswith("#"):
            continue  # unrecognised directive, ignored
        if not active():
            continue
        # '$name' references a prior '#define name value' (FLUKA/flair
        # macro substitution); pragma lines like '$start_translat ...'
        # have no matching define and pass through unchanged.
        out.append(RawLine(i, substitute(line)))
    return out


class FlukaInput:
    """Parses section boundaries once; hands slices to the other modules."""

    def __init__(self, path: str):
        self.path = path
        with open(path, "r", errors="replace") as f:
            raw_lines = f.readlines()
        self.lines = _strip_preprocessor(raw_lines)
        self._find_sections()

    def _find_sections(self) -> None:
        geobegin = geoend1 = geoend2 = None
        for idx, rl in enumerate(self.lines):
            first_tok = rl.text.split()[0] if rl.text.split() else ""
            if first_tok == "GEOBEGIN" and geobegin is None:
                geobegin = idx
            elif first_tok == "END" and geobegin is not None and geoend1 is None:
                geoend1 = idx
            elif first_tok == "END" and geoend1 is not None and geoend2 is None:
                geoend2 = idx
            elif first_tok == "GEOEND" and geoend2 is not None:
                self.geoend_idx = idx
                break
        if geobegin is None or geoend1 is None or geoend2 is None:
            raise ValueError(
                "could not locate GEOBEGIN/END/END/GEOEND geometry markers"
            )
        self.geobegin_idx = geobegin
        self.bodies_end_idx = geoend1
        self.regions_end_idx = geoend2

    @property
    def body_lines(self) -> list[RawLine]:
        # skip GEOBEGIN line itself and the two blackbody-flag header lines
        # ("0 0 MC-CAD") that follow it
        return self.lines[self.geobegin_idx + 2 : self.bodies_end_idx]

    @property
    def region_lines(self) -> list[RawLine]:
        return self.lines[self.bodies_end_idx + 1 : self.regions_end_idx]

    @property
    def lattice_lines(self) -> list[RawLine]:
        """FLUKA's real geometry-block structure is GEOBEGIN, bodies, END,
        regions, END, [LATTICE cards], GEOEND -- the LATTICE cards
        (confirmed at lines 3701-3731 in the source file, i.e. between the
        second END at 3695 and GEOEND at 3743) live in this last slice,
        not before the second END and not after GEOEND."""
        return self.lines[self.regions_end_idx + 1 : self.geoend_idx]

    @property
    def tail_lines(self) -> list[RawLine]:
        """Everything after GEOEND: MATERIAL/COMPOUND/ASSIGNMA/MGNFIELD/
        ROT-DEFI cards."""
        return self.lines[self.geoend_idx + 1 :]

    def tail_cards_by_format(self) -> list[tuple[str, RawLine]]:
        """The tail alternates between FLUKA 'FREE' (comma-separated) and
        'FIXED' (10-column fields) format, toggled by bare FREE/FIXED
        cards (confirmed at lines 3744/3854/6632/6679). MATERIAL/COMPOUND/
        ASSIGNMA live in FIXED stretches; the accelerator-style MGNFIELD
        and all ROT-DEFI cards live in FREE (comma) stretches. Returns
        (mode, line) pairs with the FREE/FIXED marker lines themselves
        removed; mode is 'free' or 'fixed'."""
        mode = "fixed"  # cards before the first FREE/FIXED marker (none here)
        out: list[tuple[str, RawLine]] = []
        for rl in self.tail_lines:
            first_tok = rl.text.split()[0] if rl.text.split() else ""
            if first_tok == "FREE":
                mode = "free"
                continue
            if first_tok == "FIXED":
                mode = "fixed"
                continue
            out.append((mode, rl))
        return out
