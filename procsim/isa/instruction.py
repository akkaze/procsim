from procsim.isa.opcode import (
    CONDITIONAL_BRANCHES,
    FP_ARITHMETIC,
    FP_CLASSIFY,
    FP_CSR,
    FP_DESTINATION_F,
    FP_F_FROM_X,
    FP_FUSED,
    FP_INSTRUCTIONS,
    FP_LOADS,
    FP_MIN_MAX,
    FP_SIGN_INJECTION,
    FP_SOURCE1_F,
    FP_SOURCE2_F,
    FP_STORES,
    FP_X_FROM_F,
    FP_COMPARES,
    IMMEDIATE_ALU,
    LOADS,
    REGISTER_ALU,
    STORES,
    VECTOR_ALU,
    VECTOR_CONFIG,
    VECTOR_INSTRUCTIONS,
    VECTOR_LOADS,
    VECTOR_STORES,
    VECTOR_VI_ALU,
    VECTOR_VV_ALU,
    Opcode,
)


class RiscvInstruction:
    def __init__(self, op, pc, rd=None, rs1=None, rs2=None, imm=0, raw=0,
                 vtype=None, rs3=None):
        if not isinstance(op, Opcode):
            raise TypeError('op must be an Opcode')
        rd_prefix = 'v' if op in VECTOR_ALU | VECTOR_LOADS else 'x'
        rs1_prefix = 'v' if op in VECTOR_VV_ALU else 'x'
        rs2_prefix = 'v' if op in VECTOR_ALU | VECTOR_STORES else 'x'
        rs3_prefix = 'x'
        if op in FP_INSTRUCTIONS:
            rd_prefix = 'f' if op in FP_DESTINATION_F else 'x'
            rs1_prefix = 'f' if op in FP_SOURCE1_F else 'x'
            rs2_prefix = 'f' if op in FP_SOURCE2_F else 'x'
            rs3_prefix = 'f' if op in FP_FUSED else 'x'
        self.op = op
        self.pc = pc
        self.rd = rd_prefix + str(rd) if rd is not None else None
        self.rs1 = rs1_prefix + str(rs1) if rs1 is not None else None
        self.rs2 = rs2_prefix + str(rs2) if rs2 is not None else None
        self.rs3 = rs3_prefix + str(rs3) if rs3 is not None else None
        self.imm = imm
        self.raw = raw
        self.vector = op in VECTOR_INSTRUCTIONS
        self.vtype = vtype
        self.vl = None
        self.vm = 1
        self.branch_info = None

    def __repr__(self):
        return ('RiscvInstruction(%r, pc=%r, rd=%r, rs1=%r, rs2=%r, rs3=%r, '
                'imm=%r)' % (self.op, self.pc, self.rd, self.rs1, self.rs2,
                             self.rs3, self.imm))

    def __str__(self):
        mnemonic = self.op.mnemonic
        if self.op in FP_LOADS:
            return '%s %s, %d(%s)' % (mnemonic, self.rd, self.imm, self.rs1)
        if self.op in FP_STORES:
            return '%s %s, %d(%s)' % (mnemonic, self.rs2, self.imm, self.rs1)
        if self.op in FP_FUSED:
            return '%s %s, %s, %s, %s' % (
                mnemonic, self.rd, self.rs1, self.rs2, self.rs3)
        if self.op == Opcode.FSQRT_S:
            return '%s %s, %s' % (mnemonic, self.rd, self.rs1)
        if self.op in (FP_ARITHMETIC | FP_SIGN_INJECTION | FP_MIN_MAX
                       | FP_COMPARES):
            return '%s %s, %s, %s' % (
                mnemonic, self.rd, self.rs1, self.rs2)
        if self.op in FP_CLASSIFY | FP_X_FROM_F | FP_F_FROM_X:
            return '%s %s, %s' % (mnemonic, self.rd, self.rs1)
        if self.op in FP_CSR:
            if self.op in (Opcode.FSRMI, Opcode.FSFLAGSI):
                return '%s %s, %d' % (mnemonic, self.rd, self.imm)
            if self.rs1 is None:
                return '%s %s' % (mnemonic, self.rd)
            return '%s %s, %s' % (mnemonic, self.rd, self.rs1)
        if self.op in VECTOR_CONFIG:
            if self.op == Opcode.VSETIVLI:
                return '%s %s, %d, vtype=0x%x' % (
                    mnemonic, self.rd, self.imm, self.vtype)
            if self.op == Opcode.VSETVL:
                return '%s %s, %s, %s' % (
                    mnemonic, self.rd, self.rs1, self.rs2)
            return '%s %s, %s, vtype=0x%x' % (
                mnemonic, self.rd, self.rs1, self.vtype)
        if self.op in VECTOR_LOADS:
            return '%s %s, %d(%s)' % (mnemonic, self.rd, self.imm, self.rs1)
        if self.op in VECTOR_STORES:
            return '%s %s, %d(%s)' % (mnemonic, self.rs2, self.imm, self.rs1)
        if self.op == Opcode.VMV_V_I:
            return '%s %s, %d' % (mnemonic, self.rd, self.imm)
        if self.op == Opcode.VMV_V_X:
            return '%s %s, %s' % (mnemonic, self.rd, self.rs1)
        if self.op in VECTOR_VI_ALU:
            return '%s %s, %s, %d' % (mnemonic, self.rd, self.rs2, self.imm)
        if self.op in VECTOR_ALU:
            return '%s %s, %s, %s' % (
                mnemonic, self.rd, self.rs2, self.rs1)
        if self.op in STORES:
            return '%s %s, %d(%s)' % (mnemonic, self.rs2, self.imm, self.rs1)
        if self.op in LOADS:
            return '%s %s, %d(%s)' % (mnemonic, self.rd, self.imm, self.rs1)
        if self.op in CONDITIONAL_BRANCHES:
            return '%s %s, %s, %d' % (
                mnemonic, self.rs1, self.rs2, self.imm)
        if self.op == Opcode.JALR:
            return '%s %s, %d(%s)' % (mnemonic, self.rd, self.imm, self.rs1)
        if self.op == Opcode.JAL:
            return '%s %s, %d' % (mnemonic, self.rd, self.imm)
        if self.op in (Opcode.LUI, Opcode.AUIPC):
            return '%s %s, 0x%x' % (mnemonic, self.rd, self.imm)
        if self.op in IMMEDIATE_ALU:
            return '%s %s, %s, %d' % (
                mnemonic, self.rd, self.rs1, self.imm)
        if self.op in REGISTER_ALU:
            return '%s %s, %s, %s' % (
                mnemonic, self.rd, self.rs1, self.rs2)
        return mnemonic
