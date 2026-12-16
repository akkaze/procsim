"""Opcode to RV32F operation table."""

from procsim.isa.fp.ops import (
    _sign_inject,
    fp_add,
    fp_compare,
    fp_div,
    fp_fma,
    fp_from_int,
    fp_min,
    fp_mul,
    fp_sqrt,
    fp_to_int,
    fp_classify,
)
from procsim.isa.fp.state import Fflag, FpResult
from procsim.isa.opcode import Opcode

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
    Opcode.FMV_X_W: lambda a, _, __: FpResult(a & 0xffffffff, Fflag(0)),
    Opcode.FMV_W_X: lambda a, _, __: FpResult(a & 0xffffffff, Fflag(0)),
    Opcode.FMADD_S: lambda a, b, c: fp_fma(a, b, c),
    Opcode.FMSUB_S: lambda a, b, c: fp_fma(a, b, c, negate_addend=True),
    Opcode.FNMSUB_S: lambda a, b, c: fp_fma(a, b, c, negate_product=True),
    Opcode.FNMADD_S: lambda a, b, c: fp_fma(a, b, c, negate_product=True,
                                           negate_addend=True),
}
