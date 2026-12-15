from rv_asm.opcode import Opcode

CONDITIONAL_BRANCHES = frozenset((
    Opcode.BEQ, Opcode.BNE, Opcode.BLT, Opcode.BGE,
    Opcode.BLTU, Opcode.BGEU,
))
JUMPS = frozenset((Opcode.JAL, Opcode.JALR))
LOADS = frozenset((Opcode.LB, Opcode.LH, Opcode.LW,
                   Opcode.LBU, Opcode.LHU))
STORES = frozenset((Opcode.SB, Opcode.SH, Opcode.SW))
HALTS = frozenset((Opcode.ECALL, Opcode.EBREAK))
# Hot-path membership tests use the integer value: Enum.__hash__ hashes the
# member name, which is noticeably slower than hashing an int.
CONDITIONAL_BRANCH_VALUES = frozenset(op.value for op in CONDITIONAL_BRANCHES)
HALT_VALUES = frozenset(op.value for op in HALTS)
IMMEDIATE_ALU = frozenset((
    Opcode.ADDI, Opcode.SLTI, Opcode.SLTIU, Opcode.XORI,
    Opcode.ORI, Opcode.ANDI, Opcode.SLLI, Opcode.SRLI, Opcode.SRAI,
    Opcode.LUI, Opcode.AUIPC,
))
REGISTER_ALU = frozenset((
    Opcode.ADD, Opcode.SUB, Opcode.SLL, Opcode.SLT, Opcode.SLTU,
    Opcode.XOR, Opcode.SRL, Opcode.SRA, Opcode.OR, Opcode.AND,
    Opcode.MUL, Opcode.MULH, Opcode.MULHSU, Opcode.MULHU,
    Opcode.DIV, Opcode.DIVU, Opcode.REM, Opcode.REMU,
))

VECTOR_CONFIG = frozenset((
    Opcode.VSETVLI, Opcode.VSETIVLI, Opcode.VSETVL,
))
VECTOR_VV_ALU = frozenset((
    Opcode.VADD_VV, Opcode.VSUB_VV, Opcode.VMUL_VV,
))
VECTOR_VX_ALU = frozenset((
    Opcode.VADD_VX, Opcode.VSUB_VX, Opcode.VMUL_VX,
))
VECTOR_VI_ALU = frozenset((
    Opcode.VADD_VI, Opcode.VSUB_VI,
))
VECTOR_MOVES = frozenset((Opcode.VMV_V_I, Opcode.VMV_V_X))
VECTOR_ARITHMETIC = frozenset(
    VECTOR_VV_ALU | VECTOR_VX_ALU | VECTOR_VI_ALU)
VECTOR_ALU = frozenset(VECTOR_ARITHMETIC | VECTOR_MOVES)
VECTOR_LOADS = frozenset((Opcode.VLE32_V,))
VECTOR_STORES = frozenset((Opcode.VSE32_V,))
VECTOR_INSTRUCTIONS = frozenset(
    VECTOR_CONFIG | VECTOR_ALU | VECTOR_LOADS | VECTOR_STORES)

FP_ARITHMETIC = frozenset((
    Opcode.FADD_S, Opcode.FSUB_S, Opcode.FMUL_S, Opcode.FDIV_S,
    Opcode.FSQRT_S,
))
FP_FUSED = frozenset((
    Opcode.FMADD_S, Opcode.FMSUB_S, Opcode.FNMSUB_S, Opcode.FNMADD_S,
))
FP_SIGN_INJECTION = frozenset((
    Opcode.FSGNJ_S, Opcode.FSGNJN_S, Opcode.FSGNJX_S,
))
FP_MIN_MAX = frozenset((Opcode.FMIN_S, Opcode.FMAX_S))
FP_COMPARES = frozenset((Opcode.FEQ_S, Opcode.FLT_S, Opcode.FLE_S))
FP_CLASSIFY = frozenset((Opcode.FCLASS_S,))
FP_X_FROM_F = frozenset((
    Opcode.FCVT_W_S, Opcode.FCVT_WU_S, Opcode.FMV_X_W,
))
FP_F_FROM_X = frozenset((
    Opcode.FCVT_S_W, Opcode.FCVT_S_WU, Opcode.FMV_W_X,
))
FP_CONVERTS = frozenset(FP_X_FROM_F | FP_F_FROM_X)
FP_LOADS = frozenset((Opcode.FLW,))
FP_STORES = frozenset((Opcode.FSW,))
FP_CSR = frozenset((
    Opcode.FRCSR, Opcode.FSCSR, Opcode.FRRM, Opcode.FSRM,
    Opcode.FRFLAGS, Opcode.FSFLAGS, Opcode.FSRMI, Opcode.FSFLAGSI,
))
FP_CSR_VALUES = frozenset(op.value for op in FP_CSR)
FP_ALU = frozenset(FP_ARITHMETIC | FP_FUSED | FP_SIGN_INJECTION
                   | FP_MIN_MAX | FP_CONVERTS)
FP_DESTINATION_F = frozenset((FP_ALU - FP_X_FROM_F) | FP_LOADS)
FP_SOURCE1_F = frozenset(
    FP_ARITHMETIC | FP_FUSED | FP_SIGN_INJECTION | FP_MIN_MAX
    | FP_COMPARES | FP_CLASSIFY | FP_X_FROM_F)
FP_SOURCE2_F = frozenset(
    FP_ARITHMETIC | FP_FUSED | FP_SIGN_INJECTION | FP_MIN_MAX
    | FP_COMPARES | FP_STORES)
FP_INSTRUCTIONS = frozenset(
    FP_ALU | FP_COMPARES | FP_CLASSIFY | FP_LOADS | FP_STORES | FP_CSR)
