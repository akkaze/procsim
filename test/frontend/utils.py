"""Helpers shared by the RV32IM front end and branch unit tests."""

ECALL_WORD = 0x00000073
EBREAK_WORD = 0x00100073
FENCE_WORD = 0x0ff0000f


def _instruction_state(ins):
    """Return the comparable state of a fetched or decoded instruction."""
    if hasattr(ins, 'instruction_word'):
        return (ins.pc, ins.instruction_word, ins.instruction, ins.branch_info)
    return (ins.op, ins.pc, ins.rd, ins.rs1, ins.rs2, ins.rs3, ins.imm,
            ins.raw, ins.vector, ins.vtype, ins.vl, ins.vm, ins.branch_info)


def instruction_list_equal(list1, list2):
    """Compare two instruction lists field by field.

    Compiled classes have no ``__dict__``, so the fields are listed explicitly
    instead of comparing attribute dictionaries.
    """
    return ([_instruction_state(ins) for ins in list1]
            == [_instruction_state(ins) for ins in list2])


def encode_r(rd, rs1, rs2, funct3, funct7=0, opcode=0x33):
    """Encode an R-type instruction word."""
    return ((funct7 << 25) | (rs2 << 20) | (rs1 << 15) | (funct3 << 12)
            | (rd << 7) | opcode)


def encode_i(rd, rs1, imm, funct3, opcode=0x13):
    """Encode an I-type instruction word."""
    return (((imm & 0xfff) << 20) | (rs1 << 15) | (funct3 << 12)
            | (rd << 7) | opcode)


def encode_s(rs1, rs2, imm, funct3, opcode=0x23):
    """Encode an S-type instruction word."""
    imm &= 0xfff
    return (((imm >> 5) << 25) | (rs2 << 20) | (rs1 << 15) | (funct3 << 12)
            | ((imm & 0x1f) << 7) | opcode)


def encode_b(rs1, rs2, imm, funct3, opcode=0x63):
    """Encode a B-type instruction word."""
    imm &= 0x1fff
    return (((imm >> 12) & 1) << 31
            | ((imm >> 5) & 0x3f) << 25
            | (rs2 << 20) | (rs1 << 15) | (funct3 << 12)
            | ((imm >> 1) & 0xf) << 8
            | ((imm >> 11) & 1) << 7
            | opcode)


def encode_u(rd, imm, opcode):
    """Encode a U-type instruction word."""
    return ((imm & 0xfffff000) | (rd << 7) | opcode)


def encode_j(rd, imm, opcode=0x6f):
    """Encode a J-type instruction word."""
    imm &= 0x1fffff
    return (((imm >> 20) & 1) << 31
            | ((imm >> 1) & 0x3ff) << 21
            | ((imm >> 11) & 1) << 20
            | ((imm >> 12) & 0xff) << 12
            | (rd << 7) | opcode)


def write_program(memory, words, base=0):
    """Write instruction words to a byte-addressed memory."""
    for offset, word in enumerate(words):
        memory.write(base + 4 * offset, word, 4)


class ReorderBufferStub:
    """Record the instructions a Decode unit dispatches.

    Attributes:
        log: Decoded instructions accepted so far.
        n_flush: Number of times flush was called.
        is_full: Value returned by full.
        accepts: False to model a rejected feed (e.g. no register read ports).
    """

    def __init__(self):
        self.log = []
        self.n_flush = 0
        self.is_full = False
        self.accepts = True

    def feed(self, instruction):
        if not self.accepts:
            return False
        self.log.append(instruction)
        return True

    def full(self, instruction):
        return self.is_full

    def flush(self):
        self.n_flush += 1
        self.log = []


class DecodeStub:
    """Record the food a Fetch unit feeds and count flushes.

    Attributes:
        log: Food dicts fed to Decode so far.
        n_flush: Number of times flush was called.
        is_full: Value returned by full.
    """

    def __init__(self):
        self.log = []
        self.n_flush = 0
        self.is_full = False

    def feed(self, food):
        self.log.append(food)

    def full(self):
        return self.is_full

    def flush(self):
        self.n_flush += 1
