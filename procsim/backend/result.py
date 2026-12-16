from typing import Any

from procsim.core.register import Register

class Result:
    """Result of executing an Instruction.

    Args:
        tag: Tag to identify location inside ROB.
        value: Result of executing an instruction.
        typ: Result type. Specifies the type of the Result.
            (default Register)

    Attributes:
        tag: Tag to identify location inside ROB.
        value: Result of executing an instruction.
        typ: Result type. Specifies the type of the Result.
            (default Register)
    """

    tag: str
    value: Any
    typ: Any
    flags: int

    def __init__(self, tag, value, typ=Register, flags=0) -> None:
        self.tag = tag
        self.value = value
        self.typ = typ
        self.flags = flags

    def __eq__(self, other):
        """Results are equal if they have equal tag and value attributes."""
        return (type(other) is type(self)
                and self.tag == other.tag
                and self.value == other.value
                and self.typ is other.typ
                and self.flags == other.flags)

    def __repr__(self):
        return 'Result(%r, %r, %s)' % (self.tag, self.value, self.typ.__name__)
