"""RV32F single-precision floating-point semantics built on arpfloat.

Values cross this boundary as 32-bit IEEE 754 bit patterns so that the
register file, memory, and ROB only ever carry integers. Rounding is fixed to
round-to-nearest, ties-to-even; ``frm`` is stored but only RNE is implemented.

Every operation returns an :class:`FpResult` so a value and its exception
flags always travel together as one named record.

Layout: ``state`` holds fcsr/flags/result records, ``bits`` holds bit-pattern
and rounding helpers, ``ops`` holds the arithmetic/comparison/conversion
semantics, and ``dispatch`` maps opcodes onto ``ops``.
"""

from procsim.isa.fp.bits import (
    CANONICAL_NAN,
    FP32,
    FP32_MAX,
    FP128,
    MIN_NORMAL,
    SIGN_MASK,
    UINT32_MASK,
    fp_from_bits,
    fp_to_bits,
)
from procsim.isa.fp.dispatch import FP_OPERATIONS
from procsim.isa.fp.ops import (
    fp_add,
    fp_classify,
    fp_compare,
    fp_div,
    fp_fma,
    fp_from_int,
    fp_min,
    fp_mul,
    fp_sqrt,
    fp_to_int,
)
from procsim.isa.fp.state import (
    FCSR_MASK,
    FFLAGS_MASK,
    FRM_MASK,
    FRM_SHIFT,
    Fflag,
    FloatState,
    FpResult,
)

__all__ = [
    'CANONICAL_NAN', 'FCSR_MASK', 'FFLAGS_MASK', 'FP32', 'FP32_MAX', 'FP128',
    'FRM_MASK', 'FRM_SHIFT', 'MIN_NORMAL', 'SIGN_MASK', 'UINT32_MASK', 'Fflag',
    'FloatState', 'FpResult', 'FP_OPERATIONS', 'fp_add', 'fp_classify',
    'fp_compare', 'fp_div', 'fp_fma', 'fp_from_bits', 'fp_from_int', 'fp_min',
    'fp_mul', 'fp_sqrt', 'fp_to_bits', 'fp_to_int',
]
