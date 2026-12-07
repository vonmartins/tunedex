"""Plans made through the protocol, kept by id until applied or discarded."""

import secrets
from collections import OrderedDict
from dataclasses import dataclass

from tunedex.planning import Plan


@dataclass(frozen=True, slots=True)
class RestorePlan:
    """A planned restore of one snapshot, by target and id."""

    target: str
    snapshot: str


Kept = Plan | RestorePlan

MAX_PLANS = 16


class PlanRegistry:
    """At most ``MAX_PLANS`` plans; adding one more discards the oldest."""

    def __init__(self, limit: int = MAX_PLANS) -> None:
        self._plans: OrderedDict[str, Kept] = OrderedDict()
        self._limit = limit

    def add(self, plan: Kept) -> str:
        plan_id = secrets.token_hex(8)
        self._plans[plan_id] = plan
        while len(self._plans) > self._limit:
            self._plans.popitem(last=False)
        return plan_id

    def pop(self, plan_id: str) -> Kept | None:
        return self._plans.pop(plan_id, None)

    def __len__(self) -> int:
        return len(self._plans)
