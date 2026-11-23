"""Book1 structure: which columns are decompositions of others, which are not additive, which
dimensions nest (ledger K-050..K-059). Measured on the real Sep FY27 extract; if a new Book1 breaks an
identity, this lane fails loudly instead of the engine silently double counting."""

import pytest

pytestmark = pytest.mark.data

TOL = 0.05  # k$


@pytest.fixture(scope="module")
def mmb(real_load):
    return real_load.fact[real_load.fact["B"] == "MMB"]


def s(df, col):
    return float(df[col].fillna(0).sum())


@pytest.mark.parametrize(
    "bw, actual, plan",
    [
        ("Sales B/(W) Plan", "Sales", "Sales Plan"),
        ("Revenue B/(W) Plan", "Revenue", "Revenue Plan"),
        ("Contract CI B/(W) Plan", "Contract CI", "Contract CI Plan"),
    ],
)
def test_bw_plan_is_actual_minus_plan_row_by_row(mmb, bw, actual, plan):
    # K-050: B/(W) is derived, never an independent amount (never add it to actual or plan).
    gap = (mmb[bw].fillna(0) - (mmb[actual].fillna(0) - mmb[plan].fillna(0))).abs()
    assert (gap < 0.01).all()


def test_current_fy_backlog_is_sum_of_quarters(mmb):
    # K-051
    q = sum(s(mmb, f"Current FYQ{i} Backlog") for i in range(1, 5))
    assert abs(s(mmb, "Current FY Backlog") - q) < TOL


def test_total_backlog_includes_years_beyond_next_fy(mmb):
    # K-052: Total = Current FY + Next FY + later years (Sep FY27: 387.000 k$ beyond FY28).
    beyond = s(mmb, "Total Backlog") - s(mmb, "Current FY Backlog") - s(mmb, "Next FY Backlog")
    assert beyond > 0


def test_mu_controllable_income_is_cci_minus_bd_minus_overhead(mmb):
    # K-053
    muci = s(mmb, "Contract CI") - s(mmb, "Business Development") - s(mmb, "Overhead")
    assert abs(s(mmb, "Market Unit Controllable Income") - muci) < TOL


def test_book_to_bill_column_is_not_the_prd_b2b(mmb):
    # K-054: the PRD B2B KPI is Sales/Revenue (calculated field); the Book1 "Book to Bill" column is a
    # different amount (33.664 vs Sales 31.117) and must not be used for B2B.
    assert abs(s(mmb, "Book to Bill") - s(mmb, "Sales")) > 100


def test_gilc_columns_are_not_restated_minus_py(mmb):
    # K-055: "Sales GILC"/"Revenue GILC" columns are not Restated − PY; GILC% is computed from
    # Restated/PY (K-012), never from these columns.
    assert abs(s(mmb, "Revenue GILC") - (s(mmb, "Revenue Restated") - s(mmb, "Revenue Prior Year"))) > 100


def test_cci_pct_backlog_columns_are_not_additive(mmb):
    # K-056: per-row percentages; their sum is meaningless (Sep FY27: −17.477.075).
    assert abs(s(mmb, "Total CCI % Backlog")) > 1e6


def test_sub_ind_nests_strictly_in_sub_cg(mmb):
    # K-057: Sub-Ind → exactly one Sub-CG (a true hierarchy level).
    assert (mmb.groupby("Sub-Ind")["Sub-CG"].nunique() <= 1).all()


def test_cluster_is_cross_cutting_not_nested(mmb):
    # K-058: Cluster is NOT nested in Sub-Ind (e.g. International Delivery under several Sub-Ind):
    # it is a separate grouping, so Cluster totals must be built from rows, never by summing Sub-Ind.
    assert (mmb.groupby("Cluster")["Sub-Ind"].nunique() > 1).any()
