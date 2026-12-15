from mypy_extensions import mypyc_attr


@mypyc_attr(allow_interpreted_subclasses=True)
class Clocked:
    """A Clocked component changes state based on the tick of a Clock.

    Separating the state computation from the state advancement allows a set of
    Clocked instances to interact and compute a new state deterministically
    regardless of the order that the tick method is called on each.

    This is a plain (non-trait) base class so that subclasses compile to mypyc
    native classes. Interpreted subclasses (test stubs) remain supported via
    ``allow_interpreted_subclasses``.
    """

    def __init__(self) -> None:
        # Explicit so subclasses' super().__init__() never resolves to
        # object.__init__, which mypyc's self-leak analysis cannot handle.
        pass

    def operate(self) -> None:
        """Compute the future state.

        The Clocked component should compute its own updated future state and
        effect the future state of other components as necessary.
        """
        raise NotImplementedError

    def trigger(self) -> None:
        """Trigger state change.

        The Clocked component's future state should become its current state
        and a new future state should be initialized.
        """
        raise NotImplementedError

    def tick(self) -> None:
        """Operate and trigger the clocked component, in that order."""
        self.operate()
        self.trigger()
