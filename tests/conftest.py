"""Udostępnij custom_components z repo (pakiet testowy phcc ma własny)."""
from pathlib import Path

import custom_components

_ROOT = str(Path(__file__).parent.parent / "custom_components")
if _ROOT not in custom_components.__path__:
    custom_components.__path__.insert(0, _ROOT)
