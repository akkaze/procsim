"""IEEE 754 bit-pattern inspection and rounding helpers for RV32F."""

import struct

import arpfloat

from procsim.isa.fp.state import Fflag, FpResult

FP32 = arpfloat.FP32
FP128 = arpfloat.FP128

UINT32_MASK = 0xffffffff
SIGN_MASK = 0x80000000
CANONICAL_NAN = 0x7fc00000
FP32_MAX = 3.4028234663852886e38
MIN_NORMAL = 2.0 ** -126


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
