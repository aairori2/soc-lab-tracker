"""Run with: python -m pytest qc/tests"""
import sys
from pathlib import Path

import pandas as pd
import pytest

QC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(QC))
import soc_qc  # noqa: E402

DATA = QC / "sample_data"


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    return soc_qc.run(DATA / "results.csv", DATA / "expected.csv", DATA / "check_standards.csv",
                      tmp_path_factory.mktemp("qc"))


def checks(out, sample_id):
    f = out["flags"]
    return set(f.loc[f["sample_id"] == sample_id, "fraction"] + ":" + f.loc[f["sample_id"] == sample_id, "check"])


def by_sample(out, sample_id):
    return next(r for r in out["results"] if r["sample_id"] == sample_id)


def test_stock_formula():
    assert soc_qc.stock_mg_ha(10, 1.3, 30) == pytest.approx(39.0)       # 1 % C, BD 1.3, 30 cm
    assert soc_qc.stock_mg_ha(10, 1.3, 30, 0.1) == pytest.approx(35.1)  # 10 % coarse fragments
    assert soc_qc.stock_mg_ha(10, 0, 30) is None


def test_clean_sample_matches_hand_calculation(out):
    r = by_sample(out, "S01")
    f = r["fractions"]
    sub_equiv = 10 * 20 / (20 - 0.04)  # Part II subsample in original-soil grams
    assert f["BULK"]["c_g_kg"] == pytest.approx(9.0)
    assert f["BULK"]["stock_mg_ha"] == pytest.approx(9.0 * 1.45 * 15 * 0.1)  # 19.575
    assert f["MAOM"]["c_g_kg"] == pytest.approx(2.10 * 10 * 1.05 / sub_equiv)
    assert f["DOM"]["c_g_kg"] == pytest.approx(40 * 0.1 / sub_equiv)
    assert r["carbon_recovery"] == pytest.approx(0.9554, abs=1e-3)
    assert r["mass_recovery"] == pytest.approx(0.9770, abs=1e-3)
    assert checks(out, "S01") == set()


def test_maom_is_per_kg_soil_not_percent_of_fraction(out):
    f = by_sample(out, "S01")["fractions"]
    assert f["MAOM"]["c_g_kg"] < f["BULK"]["c_g_kg"]  # 2.1 % C of MAOM is ~2.2 g/kg soil, not 21


def test_low_maom_is_flagged_by_t_test(out):
    assert "MAOM:LOW_VS_EXPECTED" in checks(out, "S02")


def test_small_but_significant_drop_is_not_flagged(out):
    t = out["tests"]
    bulk = t[(t["sample_id"] == "S02") & (t["fraction"] == "BULK")].iloc[0]
    assert bulk["p_value"] < 0.05 and bulk["drop_pct"] < 10
    assert "BULK:LOW_VS_EXPECTED" not in checks(out, "S02")


def test_odd_replicate_trips_cv(out):
    assert "BULK:REP_CV" in checks(out, "S03")


def test_gross_weight_typed_as_mass_trips_mass_and_carbon_balance(out):
    c = checks(out, "S04")
    assert {"SAMPLE:MASS_RECOVERY", "OPOM:FRACTION_GT_BULK", "SAMPLE:C_RECOVERY"} <= c


def test_zero_bulk_density_gives_no_stock(out):
    assert "SAMPLE:MISSING_OR_ZERO" in checks(out, "S05")
    assert by_sample(out, "S05")["fractions"]["BULK"]["stock_mg_ha"] is None


def test_check_standard_drift_caught_by_anova(out):
    assert out["anova"]["p_value"] < 0.05
    assert "SOIL-STD-1:STANDARD_DRIFT" in checks(out, "ALL_RUNS")
    assert "SOIL-STD-1:STANDARD_RECOVERY" in checks(out, "R3")
    assert checks(out, "R1") == set()


def test_below_expected_test_methods():
    p, method = soc_qc.test_below_expected([1.2, 1.25, 1.18], 2.1)
    assert p < 0.001 and "t-test" in method
    p, method = soc_qc.test_below_expected([2.2, 2.1, 2.15], 2.1)  # above expected
    assert p > 0.5
    p, method = soc_qc.test_below_expected([1.0], 2.0, expected_sd=0.25)
    assert p < 0.001 and "z-score" in method
    p, method = soc_qc.test_below_expected([1.0], 2.0)
    assert p is None


def test_report_files_written(out, tmp_path):
    soc_qc.run(DATA / "results.csv", DATA / "expected.csv", DATA / "check_standards.csv", tmp_path)
    report = (tmp_path / "qc_report.md").read_text()
    assert "LOW_VS_EXPECTED" in report and "STANDARD_DRIFT" in report
    assert len(pd.read_csv(tmp_path / "qc_flags.csv")) == len(out["flags"])
