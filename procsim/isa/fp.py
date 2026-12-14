"""RV32F single-precision floating-point semantics built on arpfloat.

Values cross this boundary as 32-bit IEEE 754 bit patterns so that the
register file, memory, and ROB only ever carry integers. Rounding is fixed to
round-to-nearest, ties-to-even; ``frm`` is stored but only RNE is implemented.

Every operation returns an :class:`FpResult` so a value and its exception
flags always travel together as one named record.
"""

import math
import struct
from dataclasses import dataclass
from enum import IntFlag

import arpfloat

from procsim.isa.opcode import Opcode

FP32 = arpfloat.FP32
FP128 = arpfloat.FP128

UINT32_MASK = 0xffffffff
SIGN_MASK = 0x80000000
CANONICAL_NAN = 0x7fc00000
FP32_MAX = 3.4028234663852886e38
MIN_NORMAL = 2.0 ** -126

FFLAGS_MASK = 0x1f
FRM_SHIFT = 5
FRM_MASK = 0x7
FCSR_MASK = 0xfff


class Fflag(IntFlag):
    """Accumulated IEEE 754 exception flags in RISC-V fflags bit order."""

    NX = 0x01
    UF = 0x02
    OF = 0x04
    DZ = 0x08
    NV = 0x10


@dataclass(frozen=True)
class FpResult:
    """A 32-bit result bit pattern plus the exception flags it raised.

    ``value`` is either an IEEE 754 bit pattern or a small integer for the
    compare/classify/conversion instructions.
    """

    value: int
    flags: Fflag


class FloatState:
    """Architectural fcsr: exception flags plus the rounding-mode field."""

    def __init__(self, fcsr=0):
        self.fcsr = fcsr & FCSR_MASK

    @property
    def fflags(self) -> int:
        return self.fcsr & FFLAGS_MASK

    @fflags.setter
    def fflags(self, flags: int) -> None:
        self.fcsr = (self.fcsr & ~FFLAGS_MASK) | (flags & FFLAGS_MASK)

    @property
    def frm(self) -> int:
        return (self.fcsr >> FRM_SHIFT) & FRM_MASK

    @frm.setter
    def frm(self, frm: int) -> None:
        self.fcsr = ((self.fcsr & ~(FRM_MASK << FRM_SHIFT))
                     | ((frm & FRM_MASK) << FRM_SHIFT))

    def write_fcsr(self, fcsr):
        self.fcsr = fcsr & FCSR_MASK

    def reset(self):
        self.fcsr = 0


def _exponent(bits):
    return (bits >> 23) & 0xff


def _fraction(bits):
    return bits & 0x7fffff


def _is_nan(bits):
    return _exponent(bits) == 0xff and _fraction(bits) != 0


def _is_signaling_nan(bits):
    return _is_nan(bits) and not _fraction(bits) & 0x400000


def _is_inf(bits):
    return _exponent(bits) == 0xff and _fraction(bits) == 0


def _is_zero(bits):
    return _exponent(bits) == 0 and _fraction(bits) == 0


def _is_negative(bits):
    return bool(bits & SIGN_MASK)


def _float(bits):
    return struct.unpack('<f', struct.pack('<I', bits & UINT32_MASK))[0]


def fp_from_bits(bits):
    return arpfloat.fp64(_float(bits)).cast(FP32)


def fp_to_bits(value):
    if value.is_nan():
        return CANONICAL_NAN
    return struct.unpack('<I', struct.pack('<f', value.to_float64()))[0]


def _widen(bits):
    return fp_from_bits(bits).cast(FP128)


def _nan_flags(*bits):
    flags = Fflag(0)
    for value in bits:
        if _is_signaling_nan(value):
            flags |= Fflag.NV
    return flags


def _finalize(result, exact):
    """Round flags for a finite exact result that arpfloat rounded to FP32."""
    result_value = result.to_float64()
    exact_value = exact.to_float64()
    flags = Fflag(0)
    if abs(exact_value) > FP32_MAX:
        return FpResult(fp_to_bits(result), Fflag.OF | Fflag.NX)
    if result_value != exact_value:
        flags |= Fflag.NX
        if abs(result_value) < MIN_NORMAL:
            flags |= Fflag.UF
    return FpResult(fp_to_bits(result), flags)


def fp_add(a_bits, b_bits, subtract=False):
    """FADD.S/FSUB.S."""
    if subtract:
        b_bits ^= SIGN_MASK
    if _is_nan(a_bits) or _is_nan(b_bits):
        return FpResult(CANONICAL_NAN, _nan_flags(a_bits, b_bits))
    if _is_inf(a_bits) or _is_inf(b_bits):
        if (_is_inf(a_bits) and _is_inf(b_bits)
                and _is_negative(a_bits) != _is_negative(b_bits)):
            return FpResult(CANONICAL_NAN, Fflag.NV)
        return FpResult(a_bits if _is_inf(a_bits) else b_bits, Fflag(0))
    exact = _widen(a_bits).add(_widen(b_bits))
    return _finalize(exact.cast(FP32), exact)


def fp_mul(a_bits, b_bits):
    """FMUL.S."""
    if _is_nan(a_bits) or _is_nan(b_bits):
        return FpResult(CANONICAL_NAN, _nan_flags(a_bits, b_bits))
    if ((_is_inf(a_bits) and _is_zero(b_bits))
            or (_is_zero(a_bits) and _is_inf(b_bits))):
        return FpResult(CANONICAL_NAN, Fflag.NV)
    sign = SIGN_MASK if _is_negative(a_bits) != _is_negative(b_bits) else 0
    if _is_inf(a_bits) or _is_inf(b_bits):
        return FpResult(sign | 0x7f800000, Fflag(0))
    if _is_zero(a_bits) or _is_zero(b_bits):
        return FpResult(sign, Fflag(0))
    exact = _widen(a_bits).mul(_widen(b_bits))
    return _finalize(exact.cast(FP32), exact)


def fp_div(a_bits, b_bits):
    """FDIV.S."""
    if _is_nan(a_bits) or _is_nan(b_bits):
        return FpResult(CANONICAL_NAN, _nan_flags(a_bits, b_bits))
    if _is_inf(a_bits) and _is_inf(b_bits):
        return FpResult(CANONICAL_NAN, Fflag.NV)
    sign = SIGN_MASK if _is_negative(a_bits) != _is_negative(b_bits) else 0
    if _is_inf(a_bits):
        return FpResult(sign | 0x7f800000, Fflag(0))
    if _is_inf(b_bits):
        return FpResult(sign, Fflag(0))
    if _is_zero(b_bits):
        if _is_zero(a_bits):
            return FpResult(CANONICAL_NAN, Fflag.NV)
        return FpResult(sign | 0x7f800000, Fflag.DZ)
    if _is_zero(a_bits):
        return FpResult(sign, Fflag(0))
    exact = _widen(a_bits).div(_widen(b_bits))
    return _finalize(exact.cast(FP32), exact)


def fp_sqrt(a_bits):
    """FSQRT.S."""
    if _is_nan(a_bits):
        return FpResult(CANONICAL_NAN, _nan_flags(a_bits))
    if _is_zero(a_bits):
        return FpResult(a_bits, Fflag(0))
    if _is_negative(a_bits):
        return FpResult(CANONICAL_NAN, Fflag.NV)
    if _is_inf(a_bits):
        return FpResult(a_bits, Fflag(0))
    half = arpfloat.fp64(0.5).cast(FP128)
    result = fp_from_bits(a_bits).cast(FP128).pow(half)
    return _finalize(result.cast(FP32), result)


def fp_fma(a_bits, b_bits, c_bits, negate_product=False, negate_addend=False):
    """FMADD/FMSUB/FNMSUB/FNMADD.S with a single rounding."""
    if _is_nan(a_bits) or _is_nan(b_bits) or _is_nan(c_bits):
        return FpResult(CANONICAL_NAN, _nan_flags(a_bits, b_bits, c_bits))
    if ((_is_inf(a_bits) and _is_zero(b_bits))
            or (_is_zero(a_bits) and _is_inf(b_bits))):
        return FpResult(CANONICAL_NAN, Fflag.NV)
    if negate_product:
        a_bits ^= SIGN_MASK
    if negate_addend:
        c_bits ^= SIGN_MASK
    exact = arpfloat.fma(_widen(a_bits), _widen(b_bits), _widen(c_bits))
    result = exact.cast(FP32)
    if result.is_nan():
        return FpResult(CANONICAL_NAN, Fflag.NV)
    if exact.is_inf():
        return FpResult(fp_to_bits(result), Fflag(0))
    return _finalize(result, exact)


def _sign_inject(a_bits, b_bits, mode):
    if mode == 1:
        sign = SIGN_MASK if not _is_negative(b_bits) else 0
    elif mode == 2:
        sign = SIGN_MASK if _is_negative(a_bits) != _is_negative(b_bits) else 0
    else:
        sign = b_bits & SIGN_MASK
    return FpResult((a_bits & ~SIGN_MASK) | sign, Fflag(0))


def fp_min(a_bits, b_bits, is_max=False):
    """FMIN.S/FMAX.S with RISC-V NaN and signed-zero rules."""
    if _is_nan(a_bits) and _is_nan(b_bits):
        return FpResult(CANONICAL_NAN, _nan_flags(a_bits, b_bits))
    if _is_nan(a_bits):
        return FpResult(b_bits, _nan_flags(a_bits))
    if _is_nan(b_bits):
        return FpResult(a_bits, _nan_flags(b_bits))
    if _is_zero(a_bits) and _is_zero(b_bits):
        if is_max:
            return FpResult(a_bits if not _is_negative(a_bits) else b_bits,
                            Fflag(0))
        return FpResult(a_bits if _is_negative(a_bits) else b_bits, Fflag(0))
    left = _float(a_bits)
    right = _float(b_bits)
    if is_max:
        return FpResult(a_bits if left > right else b_bits, Fflag(0))
    return FpResult(a_bits if left < right else b_bits, Fflag(0))


def fp_compare(a_bits, b_bits, operation):
    """FEQ.S/FLT.S/FLE.S, returning 0/1 in an integer register."""
    if _is_nan(a_bits) or _is_nan(b_bits):
        flags = Fflag.NV if operation != Opcode.FEQ_S else _nan_flags(
            a_bits, b_bits)
        return FpResult(0, flags)
    left = _float(a_bits)
    right = _float(b_bits)
    if operation == Opcode.FEQ_S:
        return FpResult(int(left == right), Fflag(0))
    if operation == Opcode.FLT_S:
        return FpResult(int(left < right), Fflag(0))
    return FpResult(int(left <= right), Fflag(0))


def fp_classify(bits):
    """RISC-V FCLASS.S 10-bit classification mask."""
    if _is_nan(bits):
        return 0x100 if _is_signaling_nan(bits) else 0x200
    negative = _is_negative(bits)
    if _is_inf(bits):
        return 0x001 if negative else 0x080
    if _is_zero(bits):
        return 0x008 if negative else 0x010
    subnormal = _exponent(bits) == 0
    if negative:
        return 0x002 if subnormal else 0x004
    return 0x020 if subnormal else 0x040


def fp_to_int(bits, unsigned=False):
    """FCVT.W.S/FCVT.WU.S with saturation and the invalid flag."""
    value = _float(bits)
    if math.isnan(value):
        return FpResult(UINT32_MASK if unsigned else 0x7fffffff, Fflag.NV)
    if value == math.inf:
        return FpResult(UINT32_MASK if unsigned else 0x7fffffff, Fflag.NV)
    if value == -math.inf:
        return FpResult(0 if unsigned else 0x80000000, Fflag.NV)
    rounded = round(value)
    if unsigned:
        if rounded < 0:
            return FpResult(0, Fflag.NV)
        if rounded > UINT32_MASK:
            return FpResult(UINT32_MASK, Fflag.NV)
        return FpResult(rounded, Fflag.NX if value != rounded else Fflag(0))
    if rounded > 0x7fffffff:
        return FpResult(0x7fffffff, Fflag.NV)
    if rounded < -0x80000000:
        return FpResult(0x80000000, Fflag.NV)
    return FpResult(rounded & UINT32_MASK,
                    Fflag.NX if value != rounded else Fflag(0))


def fp_from_int(value, unsigned=False):
    """FCVT.S.W/FCVT.S.WU."""
    integer = value & UINT32_MASK
    if not unsigned and integer & SIGN_MASK:
        integer -= 1 << 32
    result = arpfloat.fp64(integer).cast(FP32)
    exact = arpfloat.fp64(integer).cast(FP128)
    return _finalize(result, exact)


FP_OPERATIONS = {
    Opcode.FADD_S: lambda a, b, _: fp_add(a, b),
    Opcode.FSUB_S: lambda a, b, _: fp_add(a, b, subtract=True),
    Opcode.FMUL_S: lambda a, b, _: fp_mul(a, b),
    Opcode.FDIV_S: lambda a, b, _: fp_div(a, b),
    Opcode.FSQRT_S: lambda a, _, __: fp_sqrt(a),
    Opcode.FSGNJ_S: lambda a, b, _: _sign_inject(a, b, 0),
    Opcode.FSGNJN_S: lambda a, b, _: _sign_inject(a, b, 1),
    Opcode.FSGNJX_S: lambda a, b, _: _sign_inject(a, b, 2),
    Opcode.FMIN_S: lambda a, b, _: fp_min(a, b),
    Opcode.FMAX_S: lambda a, b, _: fp_min(a, b, is_max=True),
    Opcode.FEQ_S: lambda a, b, _: fp_compare(a, b, Opcode.FEQ_S),
    Opcode.FLT_S: lambda a, b, _: fp_compare(a, b, Opcode.FLT_S),
    Opcode.FLE_S: lambda a, b, _: fp_compare(a, b, Opcode.FLE_S),
    Opcode.FCLASS_S: lambda a, _, __: FpResult(fp_classify(a), Fflag(0)),
    Opcode.FCVT_W_S: lambda a, _, __: fp_to_int(a),
    Opcode.FCVT_WU_S: lambda a, _, __: fp_to_int(a, unsigned=True),
    Opcode.FCVT_S_W: lambda a, _, __: fp_from_int(a),
    Opcode.FCVT_S_WU: lambda a, _, __: fp_from_int(a, unsigned=True),
    Opcode.FMV_X_W: lambda a, _, __: FpResult(a & UINT32_MASK, Fflag(0)),
    Opcode.FMV_W_X: lambda a, _, __: FpResult(a & UINT32_MASK, Fflag(0)),
    Opcode.FMADD_S: lambda a, b, c: fp_fma(a, b, c),
    Opcode.FMSUB_S: lambda a, b, c: fp_fma(a, b, c, negate_addend=True),
    Opcode.FNMSUB_S: lambda a, b, c: fp_fma(a, b, c, negate_product=True),
    Opcode.FNMADD_S: lambda a, b, c: fp_fma(a, b, c, negate_product=True,
                                           negate_addend=True),
}
