from procsim.core.clocked import Clocked


class PipelineStage(Clocked):
    """Abstract class representing a single stage in the pipeline.

    Subclasses implement ``feed``/``full`` (feedable) and ``flush`` (flushable)
    directly; those interfaces are structural and no longer require separate
    base classes, which keeps the inheritance chain single and native-friendly.
    """

    def __init__(self) -> None:
        super().__init__()
