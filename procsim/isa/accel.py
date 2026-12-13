import os

from procsim.isa.instruction import RiscvInstruction
from procsim.isa.opcode import Opcode

try:
    from procsim.isa import _procsim_accel as _native
except ImportError:  # pragma: no cover - optional native module
    _native = None

LUI = 0
AUIPC = 1

ERR_NONE = 0
ERR_COMPRESSED = 1
ERR_UNSUPPORTED_VECTOR = 2
ERR_MASKED_VECTOR = 3
ERR_VECTOR_LOAD_ENCODING = 4
ERR_MASKED_VECTOR_LOAD = 5
ERR_VECTOR_STORE_ENCODING = 6
ERR_MASKED_VECTOR_STORE = 7
ERR_ILLEGAL = 8
ERR_FP_ENCODING = 9

# Rust opcode ids follow the declaration order of the Opcode enum.
OPCODES = tuple(Opcode)

available = (_native is not None
             and not os.environ.get('PROCSIM_NO_ACCEL'))


def _register(value):
    return None if value < 0 else value


def _message(error, word, pc):
    if error == ERR_COMPRESSED:
        return 'compressed instructions are not supported: 0x%08x' % word
    if error == ERR_UNSUPPORTED_VECTOR:
        return 'unsupported vector instruction 0x%08x' % word
    if error == ERR_MASKED_VECTOR:
        return 'masked vector operations are not supported: 0x%08x' % word
    if error == ERR_VECTOR_LOAD_ENCODING:
        return 'unsupported vector load encoding 0x%08x' % word
    if error == ERR_MASKED_VECTOR_LOAD:
        return 'masked vector loads are not supported: 0x%08x' % word
    if error == ERR_VECTOR_STORE_ENCODING:
        return 'unsupported vector store encoding 0x%08x' % word
    if error == ERR_MASKED_VECTOR_STORE:
        return 'masked vector stores are not supported: 0x%08x' % word
    if error == ERR_FP_ENCODING:
        return 'unsupported floating-point encoding 0x%08x' % word
    return 'illegal instruction 0x%08x at pc 0x%08x' % (word, pc)


def decode(word, pc):
    """Decode with the Rust kernel, raising the same errors as Python."""
    op, rd, rs1, rs2, rs3, imm, vtype, error = _native.decode(word)
    if error != ERR_NONE:
        raise ValueError(_message(error, word, pc))
    if op in (LUI, AUIPC) and imm < 0:
        imm += 1 << 32
    return RiscvInstruction(
        OPCODES[op], pc,
        rd=_register(rd),
        rs1=_register(rs1),
        rs2=_register(rs2),
        rs3=_register(rs3),
        imm=imm,
        raw=word,
        vtype=_register(vtype),
    )
