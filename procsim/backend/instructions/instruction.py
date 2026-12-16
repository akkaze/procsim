import abc

class Instruction:
    """Base class for all instructions.

    Attributes:
        DELAY: Fallback execution delay. The ROB overrides this at dispatch
            time with ``PipelineTiming.instruction_delay(op)``, whose values
            come from ``configs/default/cpu/pipeline.yaml``.
    """

    DELAY: int

    def __init__(self) -> None:
        self.DELAY = 1

    @abc.abstractmethod
    def receive(self, result):
        """Replace operand with result value if operand and result tags match.

        Args:
            result: The result of executing an Instruction.
        """
        pass

    @abc.abstractmethod
    def can_dispatch(self):
        """Return True if the Instruction is ready to be dispatched."""
        pass

    @abc.abstractmethod
    def execute(self):
        """Execute the Instruction."""
        pass
