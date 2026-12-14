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


# Compile the whole package, excluding ``__main__``: ``python -m procsim`` needs
# the source module so runpy can read its code object.
#
# Third-party imports (structlog, yaml, elftools, ...) are resolved at runtime,
# so mypyc only needs to skip analysing them during the build.
MYPY_FLAGS = [
    '--ignore-missing-imports',
    '--exclude',
    'procsim/__main__[.]py',
]

setup(
    name='procsim',
    ext_modules=mypycify(MYPY_FLAGS + ['procsim'], opt_level='3',
                         debug_level='0'),
)
