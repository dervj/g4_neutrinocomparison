"""Thin, best-effort bridge to pyg4ometry's pure-geometry/pure-math code.

Why this exists: pyg4ometry's FLUKA ROT-DEFI decoding (axis selection
encoded in the WHAT1 index digits, the polar/azimuthal-angle-about-that-
axis formula, and the exact 'reverse'/transpose convention GDML rotation
tags need) is genuinely non-obvious and easy to get subtly wrong by
re-deriving it from the FLUKA manual/pattern-matching alone -- see
docs/fluka_to_geant4_mapping.md for the reverse-engineering trail that led
here. Rather than hand-transcribe those formulas (and risk a silent sign
or axis-order bug), this module calls pyg4ometry's own, real
implementation directly.

pyg4ometry's full package fails to *import* in this development
environment because its compiled CGAL/OpenCASCADE extensions can't load
(no Homebrew on this machine -- see the mapping doc). But the specific
pure-Python pieces used here (fluka.directive, fluka.card, transformation)
have no real dependency on those compiled extensions; they only fail to
import because pyg4ometry's package __init__ chain eagerly imports
unrelated compiled submodules first. So: try a normal import first (this
is all that's needed on a machine with a working pyg4ometry install,
e.g. via Homebrew); if that fails with the specific native-library
ImportError this environment hits, fall back to pre-registering inert
stub modules for the compiled-only subpackages so the pure-Python pieces
we actually use can still be imported.

If pyg4ometry is not installed at all (ImportError with no such
distribution), callers should catch that and fall back to a documented,
flagged-as-unverified path -- this module does not silently invent
geometry math as a substitute for the real thing.
"""
from __future__ import annotations

import sys
import types


def _install_stubs() -> None:
    if "pyg4ometry" in sys.modules and hasattr(sys.modules["pyg4ometry"], "geant4"):
        return  # a real (or already-stubbed) install is present

    import importlib.util

    spec = importlib.util.find_spec("pyg4ometry")
    if spec is None or not spec.submodule_search_locations:
        raise ImportError("pyg4ometry is not installed")
    pkg_path = list(spec.submodule_search_locations)

    class _AnyAttr(types.ModuleType):
        def __getattr__(self, name):
            if name.startswith("__"):
                raise AttributeError(name)
            dummy = type(name, (), {})
            setattr(self, name, dummy)
            return dummy

    def _plain(name: str) -> types.ModuleType:
        m = sys.modules.get(name) or types.ModuleType(name)
        sys.modules[name] = m
        return m

    def _anyattr(name: str) -> types.ModuleType:
        m = sys.modules.get(name)
        if not isinstance(m, _AnyAttr):
            m = _AnyAttr(name)
            sys.modules[name] = m
        return m

    pkg = _plain("pyg4ometry")
    pkg.__path__ = pkg_path

    _plain("pyg4ometry.geant4")
    _anyattr("pyg4ometry.geant4.solid")
    _anyattr("pyg4ometry.visualisation")
    _plain("pyg4ometry.pycgal")
    for sub in (
        "core",
        "geom",
        "CGAL",
        "pythonHelpers",
        "PolygonProcessing",
        "Polygon_2",
        "Polygon_with_holes_2",
        "Point_2",
    ):
        _anyattr(f"pyg4ometry.pycgal.{sub}")
    vis = _anyattr("pyg4ometry.fluka.vis")
    vis.ViewableMixin = type("ViewableMixin", (), {})


def get_modules():
    """Returns (fluka_card_module, fluka_directive_module, transformation_module).
    Raises ImportError if pyg4ometry cannot be made available at all."""
    try:
        import pyg4ometry.fluka.directive as directive  # noqa: F401
        import pyg4ometry.fluka.card as card  # noqa: F401
        import pyg4ometry.transformation as transformation  # noqa: F401

        return card, directive, transformation
    except ImportError:
        pass

    _install_stubs()
    import importlib

    card = importlib.import_module("pyg4ometry.fluka.card")
    directive = importlib.import_module("pyg4ometry.fluka.directive")
    transformation = importlib.import_module("pyg4ometry.transformation")
    return card, directive, transformation
