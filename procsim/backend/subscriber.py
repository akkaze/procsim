import abc

from mypy_extensions import mypyc_attr, trait


@mypyc_attr(allow_interpreted_subclasses=True)
@trait
class Subscriber(abc.ABC):
    """A Subscriber to a BroadcastBus."""

    @abc.abstractmethod
    def receive(self, message):
        """Receive a message from a BroadcastBus

        Args:
            message: Published message to receive.
        """
        pass
