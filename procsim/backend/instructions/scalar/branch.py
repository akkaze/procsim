from procsim.backend.instructions.instruction import Instruction

class Branch(Instruction):
    """Abstract class for Branch Instructions."""

    def __init__(self) -> None:
        super().__init__()
