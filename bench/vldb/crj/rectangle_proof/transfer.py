"""Price the native nomination ledger and check restored-column accounting."""
from .activation_dispatch import _Observed
from .owner_history import History
from .rank_dispatch import _capacity
from .rent import replay as control


EAGER = ("paid", "full")
DELAYED = ("replay", "restore")
POLICIES = EAGER + DELAYED


class _Recorded(History):
    def __init__(self, *, paid_only):
        super().__init__(paid_only=paid_only)
        self.transfer = None

    def recover(self, reverse, live):
        self.transfer = super().recover(reverse, live)
        return self.transfer

    def fields(self, width, limit):
        paid = 20 * width if limit != -1 else 0
        fields = dict(history_bytes=paid, history_nominations=len(self), history_retired=0,
                      history_promotions=0, history_assignments=0, history_limited=limit is not None)
        if self.transfer:
            fields.update(history_retired=self.transfer.retired_candidates,
                          history_promotions=len(self.transfer.state.ranks),
                          history_assignments=len(self.transfer.state.owners))
        if limit is not None and limit >= 0:
            fields["history_released_at"] = limit
        return fields


def replay(job, rows, columns, closure, policy, **limits):
    if policy not in POLICIES:
        return control(job, rows, columns, closure, policy, **limits)
    full = policy in ("full", "restore")
    delayed = policy in DELAYED
    mode = "full" if full else "paid"
    history = _Recorded(paid_only=not full) if delayed else None
    active = sum(bool(values) for values in _Observed(job).right.values())

    def flags(width):
        return 8 * ((_capacity(width, 1) + 63) // 64) if full else 0

    arm = "rent" if delayed else "switch"
    visits, decisions, fields = control(job, rows, columns, closure, arm,
                                       history=history, mode=mode, **limits)
    if delayed:
        n = len(columns) if fields["contact_index_bytes"] else 0
        fields.update(history.fields(n, limits.get("history_limit")))
        if fields["rent_request"]:
            after = len(rows) - fields["rent_rows"]
            width, extra = divmod(fields["rent_remaining"], after)
            if extra or not 0 < width <= active:
                raise ArithmeticError("invalid live roster at transition")
            fields["rent_request"] += 8 * (active - width) + flags(width)
    else:
        fields["contact_index_bytes"] += flags(active)
    return visits, decisions, fields
