from procsim.backend.instructions.scalar.binary import Binary
from procsim.backend.instructions.scalar.branch import Branch
from procsim.backend.instructions.scalar.conditional import Conditional
from procsim.backend.instructions.scalar.floating import Floating
from procsim.backend.instructions.scalar.halt import Halt
from procsim.backend.instructions.scalar.integer_logical import IntegerLogical
from procsim.backend.instructions.scalar.jump_register import JumpRegister

__all__ = [
    'Binary', 'Branch', 'Conditional', 'Floating', 'Halt', 'IntegerLogical',
    'JumpRegister',
]
