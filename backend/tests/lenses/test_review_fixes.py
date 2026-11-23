"""Fixes found on the live screens (2026-10-26): no CCI% gap without a plan; no repeated label in the agenda aside."""

from app.lenses.top_clients import account_values


class _G:
    def __init__(self, plan):
        self.revenue, self.gap, self.plan, self.backlog_months = 59.86, 59.86, plan, 2.8
        self.sales_gap, self.sales_plan = 10.0, 0.0
        self.sums = {"Missing Revenues": 0.0}
        self._k = {"CCI%": 0.4356, "CCI% B/(W) Plan": 0.4356, "B2B": 2.65, "Rev GILC%": None}

    def k(self, key):
        return self._k.get(key)


def test_cci_vs_plan_is_ns_without_plan():  # SYNTHETIC (FCC case)
    assert account_values(_G(0.0), None)["cci_vs_plan_pp"]["value"] is None
    assert account_values(_G(100.0), None)["cci_vs_plan_pp"]["value"] is not None
