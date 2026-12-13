from procsim.branch.static.static import Static

class BackTakenForwardNot(Static):
    """A Static Predictor that only predicts taken if branch points backwards."""

    def __init__(self):
        super().__init__()

    def predict(self, instruction):
        return self._branch_info(instruction, instruction.imm < 0)
