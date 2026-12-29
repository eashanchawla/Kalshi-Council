"""The only broker: it records orders and never sends them anywhere."""

from backend.schemas import Order


class DryRunBroker:
    name = "dry_run"

    def place(self, order: Order) -> Order:
        return order.model_copy(update={"broker": self.name})
