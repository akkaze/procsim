"""RV32F arithmetic, comparison, and conversion semantics."""

import math

import arpfloat

from procsim.isa.fp.bits import (
    CANONICAL_NAN,
    FP128,
    FP32,
    SIGN_MASK,
    UINT32_MASK,
    _finalize,
    _float,
    _exponent,
    _is_inf,
    _is_nan,
    _is_negative,
    _is_signaling_nan,
    _is_zero,
    _nan_flags,
    _widen,
    fp_from_bits,
    fp_to_bits,
)
from procsim.isa.fp.state import Fflag, FpResult
from procsim.isa.opcode import Opcode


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
