"""Build procsim as a mypyc-compiled C extension.

Usage:
    python setup.py build_ext --inplace
    make mypyc

Compiled ``.so`` files land next to their sources and Python imports them in
preference to the ``.py`` files, so the simulator runs unchanged.
"""
import sys

from setuptools import setup

try:
    from mypyc.build import mypycify
except ImportError:  # pragma: no cover - build-time dependency
    sys.exit('mypyc is required: pip install mypy')


# Compile the whole package, excluding modules that must stay interpreted:
#
# ``__main__``    ``python -m procsim`` needs the source module so runpy can
#                 read its code object.
# ramulator glue the C++ bridge is monkeypatched in tests, and patching module
#                 globals has no effect inside compiled modules.
#
# ``Clocked`` is a plain compiled base class (allow_interpreted_subclasses), so
# every pipeline component now compiles to a mypyc native class. Third-party
# imports (structlog, yaml, elftools, ...) are resolved at runtime, so mypyc only
# needs to skip analysing them during the build.
#
# ``cli/live_plot`` stays interpreted: the dashboard is I/O-bound (no speedup
# from compiling), and its lazily initialised matplotlib state is set through
# dynamic attributes that mypyc native classes do not accept in all build
# environments (CI compiles it as a standalone module and the tests fail with
# ``AttributeError: 'LivePlot' object has no attribute 'plt'``).
MYPY_FLAGS = [
    '--ignore-missing-imports',
    '--exclude', 'procsim/__main__[.]py',
    '--exclude', 'procsim/memory/main_memory[.]py',
    '--exclude', 'procsim/memory/ramulator2[.]py',
    '--exclude', 'procsim/cli/live_plot[.]py',
]

setup(
    name='procsim',
    ext_modules=mypycify(MYPY_FLAGS + ['procsim'], opt_level='3',
                         debug_level='0'),
)
