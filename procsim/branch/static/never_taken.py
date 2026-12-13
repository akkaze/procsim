from procsim.branch.static.static import Static

class NeverTaken(Static):
    """A Static Predictor that always predicts never taken."""

    def __init__(self):
        super().__init__()

    def predict(self, instruction):
        return self._branch_info(instruction, False)
