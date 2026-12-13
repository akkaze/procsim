from procsim.core.clocked import Clocked
from procsim.core.feedable import Feedable
from procsim.core.flushable import Flushable

class PipelineStage(Clocked, Feedable, Flushable):
    """Abstract class representing a single stage in the pipeline."""

    def __init__(self):
        super().__init__()
