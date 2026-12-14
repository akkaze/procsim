from mypy_extensions import mypyc_attr

from procsim.core.logging import get_logger

log = get_logger('broadcast_bus')


@mypyc_attr(allow_interpreted_subclasses=True)
class BroadcastBus:
    """BroadcastBus coordinates publishing a message to all subscribers.

    A subscriber must have a `receive' method that takes one argument.
    """

    def __init__(self):
        self.subscribers = set()

    def subscribe(self, component):
        """Subscribe a component so that it receives published messages.

        Args:
            component: Component to subscribe to the BroadcastBus.
        """
        self.subscribers.add(component)

    def publish(self, message):
        """Publish message to all subscribed components.

        Calls the receive method of each component passing message as the only
        argument.

        Args:
            message: Message that all subscribed components will receive.

        Raises:
            AttributeError if a subscribed component does not have a receive
            method.
        """
        log.debug('broadcast_bus.publish',
                  message=message,
                  subscribers=len(self.subscribers))
        for subscriber in self.subscribers:
            subscriber.receive(message)
