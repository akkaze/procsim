from typing import Any, Optional

from procsim.isa.instruction import RiscvInstruction
from procsim.isa.opcode import Opcode, VECTOR_VI_ALU

# Decode tables are built once at import time: building them per instruction
# dominated decode cost (about 0.9 us per word).
_BRANCH_OPS = {
    0: Opcode.BEQ, 1: Opcode.BNE, 4: Opcode.BLT,
    5: Opcode.BGE, 6: Opcode.BLTU, 7: Opcode.BGEU,
}
_LOAD_OPS = {
    0: Opcode.LB, 1: Opcode.LH, 2: Opcode.LW,
    4: Opcode.LBU, 5: Opcode.LHU,
}
_STORE_OPS = {0: Opcode.SB, 1: Opcode.SH, 2: Opcode.SW}
_IMMEDIATE_ALU_OPS = {
    0: Opcode.ADDI, 2: Opcode.SLTI, 3: Opcode.SLTIU,
    4: Opcode.XORI, 6: Opcode.ORI, 7: Opcode.ANDI,
}
# Keyed by funct3 * 256 + funct7 so the lookup hashes an int, not a tuple.
_REGISTER_ALU_OPS = {
    0 * 256 + 0: Opcode.ADD, 0 * 256 + 0x20: Opcode.SUB,
    1 * 256 + 0: Opcode.SLL, 2 * 256 + 0: Opcode.SLT,
    3 * 256 + 0: Opcode.SLTU, 4 * 256 + 0: Opcode.XOR,
    5 * 256 + 0: Opcode.SRL, 5 * 256 + 0x20: Opcode.SRA,
    6 * 256 + 0: Opcode.OR, 7 * 256 + 0: Opcode.AND,
}
_VECTOR_ALU_OPS = {
    0 * 256 + 0x00: Opcode.VADD_VV,
    0 * 256 + 0x02: Opcode.VSUB_VV,
    2 * 256 + 0x25: Opcode.VMUL_VV,
    3 * 256 + 0x00: Opcode.VADD_VI,
    3 * 256 + 0x02: Opcode.VSUB_VI,
    4 * 256 + 0x00: Opcode.VADD_VX,
    4 * 256 + 0x02: Opcode.VSUB_VX,
    6 * 256 + 0x25: Opcode.VMUL_VX,
}
_FP_FUSED_OPS = {
    0x43: Opcode.FMADD_S, 0x47: Opcode.FMSUB_S,
    0x4b: Opcode.FNMSUB_S, 0x4f: Opcode.FNMADD_S,
}
_FP_ARITHMETIC_OPS = {
    0x00: Opcode.FADD_S, 0x04: Opcode.FSUB_S,
    0x08: Opcode.FMUL_S, 0x0c: Opcode.FDIV_S,
}
_FP_CVT_OPS = {
    (0x60, 0): Opcode.FCVT_W_S, (0x60, 1): Opcode.FCVT_WU_S,
    (0x68, 0): Opcode.FCVT_S_W, (0x68, 1): Opcode.FCVT_S_WU,
}
_FP_CSR_READS = {0x001: Opcode.FRFLAGS, 0x002: Opcode.FRRM,
                 0x003: Opcode.FRCSR}
_FP_CSR_WRITES = {0x001: Opcode.FSFLAGS, 0x002: Opcode.FSRM,
                  0x003: Opcode.FSCSR}
_FP_CSR_IMMEDIATES = {0x001: Opcode.FSFLAGSI, 0x002: Opcode.FSRMI}


def decode_instruction(word: Any, pc: int = 0,
                       isa: Any = None) -> RiscvInstruction:
    """Decode one RV32IM/RV32F/RVV instruction word into a RiscvInstruction.

    When ``isa`` is provided, instructions from disabled extension groups are
    rejected as illegal.
    """
    if not isinstance(word, int) or not 0 <= word <= 0xffffffff:
        raise ValueError('instruction must be a 32-bit unsigned integer')
    instruction = _decode_word(word, pc)
    if isa is not None:
        isa.check(instruction.op)
    return instruction


def _decode_word(word: int, pc: int = 0) -> RiscvInstruction:
    if not isinstance(word, int) or not 0 <= word <= 0xffffffff:
        raise ValueError('instruction must be a 32-bit unsigned integer')
    if word & 0x3 != 0x3:
        raise ValueError('compressed instructions are not supported: 0x%08x' % word)

    opcode = word & 0x7f
    rd = (word >> 7) & 31
    funct3 = (word >> 12) & 7
    rs1 = (word >> 15) & 31
    rs2 = (word >> 20) & 31
    funct7 = (word >> 25) & 0x7f

    if opcode == 0x37:
        return RiscvInstruction(Opcode.LUI, pc, rd=rd,
                                imm=word & 0xfffff000, raw=word)
    if opcode == 0x17:
        return RiscvInstruction(Opcode.AUIPC, pc, rd=rd,
                                imm=word & 0xfffff000, raw=word)
    if opcode == 0x6f:
        immediate = (((word >> 31) & 1) << 20
                     | ((word >> 12) & 0xff) << 12
                     | ((word >> 20) & 1) << 11
                     | ((word >> 21) & 0x3ff) << 1)
        return RiscvInstruction(Opcode.JAL, pc, rd=rd,
                                imm=_sign_extend(immediate, 21), raw=word)
    if opcode == 0x67 and funct3 == 0:
        return RiscvInstruction(Opcode.JALR, pc, rd=rd, rs1=rs1,
                                imm=_sign_extend(word >> 20, 12), raw=word)
    if opcode == 0x63 and funct3 in (0, 1, 4, 5, 6, 7):
        op = _BRANCH_OPS[funct3]
        immediate = (((word >> 31) & 1) << 12
                     | ((word >> 7) & 1) << 11
                     | ((word >> 25) & 0x3f) << 5
                     | ((word >> 8) & 0xf) << 1)
        return RiscvInstruction(op, pc, rs1=rs1, rs2=rs2,
                                imm=_sign_extend(immediate, 13), raw=word)
    if opcode == 0x03 and funct3 in (0, 1, 2, 4, 5):
        op = _LOAD_OPS[funct3]
        return RiscvInstruction(op, pc, rd=rd, rs1=rs1,
                                imm=_sign_extend(word >> 20, 12), raw=word)
    if opcode == 0x23 and funct3 in (0, 1, 2):
        op = _STORE_OPS[funct3]
        immediate = ((word >> 25) << 5) | rd
        return RiscvInstruction(op, pc, rs1=rs1, rs2=rs2,
                                imm=_sign_extend(immediate, 12), raw=word)
    if opcode == 0x13:
        op = _IMMEDIATE_ALU_OPS.get(funct3)
        immediate = _sign_extend(word >> 20, 12)
        if funct3 == 1 and funct7 == 0:
            op = Opcode.SLLI
            immediate = rs2
        elif funct3 == 5 and funct7 in (0, 0x20):
            op = Opcode.SRLI if funct7 == 0 else Opcode.SRAI
            immediate = rs2
        if op is not None:
            return RiscvInstruction(op, pc, rd=rd, rs1=rs1,
                                    imm=immediate, raw=word)
    if opcode == 0x33:
        if funct7 == 1:
            op = (
                Opcode.MUL, Opcode.MULH, Opcode.MULHSU, Opcode.MULHU,
                Opcode.DIV, Opcode.DIVU, Opcode.REM, Opcode.REMU,
            )[funct3]
        else:
            op = _REGISTER_ALU_OPS.get(funct3 * 256 + funct7)
        if op is not None:
            return RiscvInstruction(op, pc, rd=rd, rs1=rs1, rs2=rs2,
                                    raw=word)
    if opcode == 0x07 and funct3 == 2:
        return RiscvInstruction(Opcode.FLW, pc, rd=rd, rs1=rs1,
                                imm=_sign_extend(word >> 20, 12), raw=word)
    if opcode == 0x27 and funct3 == 2:
        immediate = ((word >> 25) << 5) | rd
        return RiscvInstruction(Opcode.FSW, pc, rs1=rs1, rs2=rs2,
                                imm=_sign_extend(immediate, 12), raw=word)
    if opcode in (0x43, 0x47, 0x4b, 0x4f):
        return _decode_fp_fused(word, pc, opcode, rd, rs1, rs2, funct3)
    if opcode == 0x53:
        return _decode_fp_alu(word, pc, rd, rs1, rs2, funct3, funct7)
    if opcode == 0x73:
        fp_csr = _decode_fp_csr(word, pc, rd, rs1, funct3)
        if fp_csr is not None:
            return fp_csr
    if opcode == 0x57 and funct3 == 7:
        if funct7 == 0x40:
            return RiscvInstruction(Opcode.VSETVL, pc, rd=rd,
                                    rs1=rs1, rs2=rs2, raw=word)
        if word >> 30 == 3:
            return RiscvInstruction(Opcode.VSETIVLI, pc, rd=rd,
                                    imm=(word >> 15) & 0x1f,
                                    vtype=(word >> 20) & 0x3ff, raw=word)
        return RiscvInstruction(Opcode.VSETVLI, pc, rd=rd, rs1=rs1,
                                vtype=(word >> 20) & 0x7ff, raw=word)
    if opcode == 0x57:
        return _decode_vector_alu(word, pc, funct3, rd, rs1, rs2)
    if opcode == 0x07 and funct3 == 6:
        if (word >> 29) & 0x7 or (word >> 28) & 1 or (word >> 26) & 0x3:
            raise ValueError('unsupported vector load encoding 0x%08x' % word)
        if not (word >> 25) & 1:
            raise ValueError('masked vector loads are not supported: 0x%08x'
                             % word)
        return RiscvInstruction(Opcode.VLE32_V, pc, rd=rd,
                                rs1=rs1, raw=word)
    if opcode == 0x27 and funct3 == 6:
        if (word >> 29) & 0x7 or (word >> 28) & 1 or (word >> 26) & 0x3:
            raise ValueError('unsupported vector store encoding 0x%08x' % word)
        if not (word >> 25) & 1:
            raise ValueError('masked vector stores are not supported: 0x%08x'
                             % word)
        return RiscvInstruction(Opcode.VSE32_V, pc, rs1=rs1, rs2=rd,
                                raw=word)
    if opcode == 0x0f and funct3 == 0:
        return RiscvInstruction(Opcode.FENCE, pc, raw=word)
    if word == 0x00000073:
        return RiscvInstruction(Opcode.ECALL, pc, raw=word)
    if word == 0x00100073:
        return RiscvInstruction(Opcode.EBREAK, pc, raw=word)
    raise ValueError('illegal instruction 0x%08x at pc 0x%08x' % (word, pc))


def _decode_vector_alu(word: int, pc: int, funct3: int, rd: int, rs1: int,
                       rs2: int) -> RiscvInstruction:
    funct6 = (word >> 26) & 0x3f
    if not (word >> 25) & 1:
        raise ValueError('masked vector operations are not supported: 0x%08x'
                         % word)
    operations = _VECTOR_ALU_OPS
    operation = operations.get(funct3 * 256 + funct6)
    if funct6 == 0x17 and funct3 == 3:
        operation = Opcode.VMV_V_I
    elif funct6 == 0x17 and funct3 == 4:
        operation = Opcode.VMV_V_X
    if operation is None:
        raise ValueError('unsupported vector instruction 0x%08x' % word)

    instruction = RiscvInstruction(operation, pc, rd=rd, rs1=rs1, rs2=rs2,
                                   raw=word)
    if operation == Opcode.VMV_V_I:
        instruction.rs1 = None
        instruction.rs2 = None
        instruction.imm = _sign_extend(rs1, 5)
    elif operation == Opcode.VMV_V_X:
        instruction.rs2 = None
    elif operation in VECTOR_VI_ALU:
        instruction.rs1 = None
        instruction.imm = _sign_extend(rs1, 5)
    return instruction


def _check_rounding_mode(funct3: int, word: int) -> None:
    # 0 is RNE and 7 selects the dynamic frm register; other modes are
    # intentionally unimplemented because the engine only rounds RNE.
    if funct3 not in (0, 7):
        raise ValueError('unsupported floating-point encoding 0x%08x' % word)


def _decode_fp_fused(word: int, pc: int, opcode: int, rd: int, rs1: int,
                     rs2: int, funct3: int) -> RiscvInstruction:
    if (word >> 25) & 0x3:
        raise ValueError('unsupported floating-point encoding 0x%08x' % word)
    _check_rounding_mode(funct3, word)
    operation = _FP_FUSED_OPS[opcode]
    return RiscvInstruction(operation, pc, rd=rd, rs1=rs1, rs2=rs2,
                            rs3=(word >> 27) & 0x1f, raw=word)


def _decode_fp_alu(word: int, pc: int, rd: int, rs1: int, rs2: int,
                   funct3: int, funct7: int) -> RiscvInstruction:
    arithmetic = _FP_ARITHMETIC_OPS
    if funct7 in arithmetic:
        _check_rounding_mode(funct3, word)
        return RiscvInstruction(arithmetic[funct7], pc, rd=rd, rs1=rs1,
                                rs2=rs2, raw=word)
    if funct7 == 0x2c and rs2 == 0:
        _check_rounding_mode(funct3, word)
        return RiscvInstruction(Opcode.FSQRT_S, pc, rd=rd, rs1=rs1, raw=word)
    if funct7 == 0x10 and funct3 in (0, 1, 2):
        operation = (Opcode.FSGNJ_S, Opcode.FSGNJN_S,
                     Opcode.FSGNJX_S)[funct3]
        return RiscvInstruction(operation, pc, rd=rd, rs1=rs1, rs2=rs2,
                                raw=word)
    if funct7 == 0x14 and funct3 in (0, 1):
        operation = Opcode.FMIN_S if funct3 == 0 else Opcode.FMAX_S
        return RiscvInstruction(operation, pc, rd=rd, rs1=rs1, rs2=rs2,
                                raw=word)
    if funct7 == 0x50 and funct3 in (0, 1, 2):
        operation = (Opcode.FLE_S, Opcode.FLT_S, Opcode.FEQ_S)[funct3]
        return RiscvInstruction(operation, pc, rd=rd, rs1=rs1, rs2=rs2,
                                raw=word)
    if funct7 in (0x60, 0x68) and rs2 in (0, 1):
        _check_rounding_mode(funct3, word)
        operations = _FP_CVT_OPS
        return RiscvInstruction(operations[(funct7, rs2)], pc, rd=rd,
                                rs1=rs1, raw=word)
    if funct7 == 0x70 and rs2 == 0:
        if funct3 == 0:
            return RiscvInstruction(Opcode.FMV_X_W, pc, rd=rd, rs1=rs1,
                                    raw=word)
        if funct3 == 1:
            return RiscvInstruction(Opcode.FCLASS_S, pc, rd=rd, rs1=rs1,
                                    raw=word)
    if funct7 == 0x78 and rs2 == 0 and funct3 == 0:
        return RiscvInstruction(Opcode.FMV_W_X, pc, rd=rd, rs1=rs1, raw=word)
    raise ValueError('unsupported floating-point encoding 0x%08x' % word)


def _decode_fp_csr(word: int, pc: int, rd: int, rs1: int,
                   funct3: int) -> Optional[RiscvInstruction]:
    csr = word >> 20
    if csr not in (0x001, 0x002, 0x003) or funct3 == 0:
        return None
    reads = _FP_CSR_READS
    writes = _FP_CSR_WRITES
    immediates = _FP_CSR_IMMEDIATES
    if funct3 == 2 and rs1 == 0:
        return RiscvInstruction(reads[csr], pc, rd=rd, raw=word)
    if funct3 == 1:
        return RiscvInstruction(writes[csr], pc, rd=rd, rs1=rs1, raw=word)
    if funct3 == 5 and csr in immediates:
        return RiscvInstruction(immediates[csr], pc, rd=rd, imm=rs1, raw=word)
    raise ValueError('unsupported floating-point encoding 0x%08x' % word)


def _sign_extend(value: int, width: int) -> int:
    sign = 1 << (width - 1)
    return (value ^ sign) - sign
