"""Opcode classification used by ReorderBuffer dispatch.

Every instruction is classified once, at import time, so the per-instruction
dispatch and the per-cycle commit loop compare small ints instead of hashing
the Opcode Enum (``op in frozenset`` hashes the member name each time).
"""

from procsim.isa.opcode import (
    CONDITIONAL_BRANCHES,
    FP_CSR,
    FP_INSTRUCTIONS,
    FP_LOADS,
    FP_STORES,
    HALTS,
    JUMPS,
    LOADS,
    STORES,
    VECTOR_ALU,
    VECTOR_CONFIG,
    VECTOR_LOADS,
    VECTOR_STORES,
    Opcode,
)

QUEUE_REGISTER = 0
QUEUE_MEMORY = 1
QUEUE_CONTROL = 2

KIND_INTEGER = 0
KIND_HALT = 1
KIND_FENCE = 2
KIND_BRANCH = 3
KIND_JUMP = 4
KIND_LOAD = 5
KIND_STORE = 6
KIND_FP_LOAD = 7
KIND_FP_STORE = 8
KIND_FP_CSR = 9
KIND_FP = 10
KIND_VECTOR_CONFIG = 11
KIND_VECTOR_ALU = 12
KIND_VECTOR_LOAD = 13
KIND_VECTOR_STORE = 14


def dispatch_kind(op: Opcode) -> int:
    """Return how ``feed`` must dispatch one opcode."""
    if op in HALTS:
        return KIND_HALT
    if op == Opcode.FENCE:
        return KIND_FENCE
    if op in CONDITIONAL_BRANCHES:
        return KIND_BRANCH
    if op in JUMPS:
        return KIND_JUMP
    if op in LOADS:
        return KIND_LOAD
    if op in STORES:
        return KIND_STORE
    if op in FP_LOADS:
        return KIND_FP_LOAD
    if op in FP_STORES:
        return KIND_FP_STORE
    if op in FP_CSR:
        return KIND_FP_CSR
    if op in FP_INSTRUCTIONS:
        return KIND_FP
    if op in VECTOR_CONFIG:
        return KIND_VECTOR_CONFIG
    if op in VECTOR_ALU:
        return KIND_VECTOR_ALU
    if op in VECTOR_LOADS:
        return KIND_VECTOR_LOAD
    if op in VECTOR_STORES:
        return KIND_VECTOR_STORE
    return KIND_INTEGER


def queue_type(op: Opcode) -> int:
    """Return the execution queue an opcode is dispatched to."""
    if (op in LOADS or op in STORES or op in FP_LOADS or op in FP_STORES
            or op in VECTOR_LOADS or op in VECTOR_STORES):
        return QUEUE_MEMORY
    if op in FP_CSR:
        return QUEUE_CONTROL
    if (op in HALTS or op == Opcode.JAL or op == Opcode.FENCE
            or op in VECTOR_CONFIG):
        return QUEUE_CONTROL
    return QUEUE_REGISTER


DISPATCH_KIND = {op.value: dispatch_kind(op) for op in Opcode}
QUEUE_TYPE = {op.value: queue_type(op) for op in Opcode}
