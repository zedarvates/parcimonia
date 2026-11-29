"""Compatibility alias: tiberium_ai.asset_expectation_constraints moved to tiberium_ai.assets.asset_expectation_constraints.

The implementation lives in the assets sub-package; this old import
path keeps working unchanged. The module object registered under this
name IS the implementation, so every public and private name stays
importable from here, and monkeypatching through this path (which the
test suite does) still reaches the implementation's globals.
"""

import sys

from .assets import asset_expectation_constraints as _impl

sys.modules[__name__] = _impl
