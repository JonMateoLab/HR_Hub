from app.analysis.chart_titles import chart_title, dimension_label, measure_label


def test_business_language_titles():
    assert chart_title("Sales B/(W) Plan", ["Master Client Level 1 Name"]) == "Sales vs plan por cliente"
    assert chart_title("Revenue B/(W) Plan", ["Sub-CG"]) == "Revenue vs plan por Sub-CG"
    assert (
        chart_title("Revenue", ["Sub-CG", "Cluster"], prefix="Composición de ")
        == "Composición de Revenue por Sub-CG / cluster"
    )
    assert chart_title("Sales B/(W) Plan", ["Sub-CG"], suffix=" (desviación)").endswith("(desviación)")


def test_measure_variants_and_fallback():
    assert measure_label("CCI% B/(W) LFY") == "CCI% vs LFY"
    assert measure_label("Sales B/(W) Plan Operations") == "Sales vs plan (Operations)"
    assert measure_label("Revenue") == "Revenue"
    assert dimension_label("Unknown Col") == "Unknown Col"
