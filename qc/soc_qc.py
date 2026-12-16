"""SOC fractionation QC pipeline.

Reads the "CSV — Carbon Results" export from the lab tracker (one row per
sample and fraction), converts carbon to g C/kg soil and Mg C/ha, and flags
results that need a second look.

Usage:
    python qc/soc_qc.py --results qc/sample_data/results.csv \
        --expected qc/sample_data/expected.csv \
        --standards qc/sample_data/check_standards.csv \
        --out qc/output

Checks
    Rule-based (same formulas and limits as carbon.js in the web app):
        MISSING_OR_ZERO   a required value is blank, zero or negative
        RANGE             mean carbon or bulk density is outside a plausible range
        REP_CV            replicates disagree (CV above the limit)
        MASS_RECOVERY     solid fractions don't add back to ~100 % of the soil
        FRACTION_GT_BULK  a fraction holds more carbon than the bulk soil
        C_RECOVERY        fractions don't add back to ~100 % of bulk carbon
    Statistical:
        LOW_VS_EXPECTED   one-sided test that the replicate mean is below the
                          expected value for that site, depth and fraction,
                          and at least min_drop_pct below it
        STANDARD_RECOVERY check standard mean is off its certified value
        STANDARD_DRIFT    one-way ANOVA says check standard results differ
                          between analyzer runs
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

import pandas as pd
from scipy import stats

# FPOM is one fraction: the dry (Part I) and wet (Part II-A) separations are
# combined into one cup, weighed once and analyzed once.
FRACTIONS = ["BULK", "FPOM", "DOM", "OPOM", "MAOM"]
SOLID = ["FPOM", "OPOM", "MAOM"]
PARTS = ["FPOM", "DOM", "OPOM", "MAOM"]

# Keep in step with LIMITS in carbon.js.
LIMITS = {
    "c_range": {  # % C, except DOM in mg C/L
        "BULK": (0.1, 15),
        "FPOM": (2, 50),
        "DOM": (0.5, 200),
        "OPOM": (0.05, 50),
        "MAOM": (0.1, 10),
    },
    "bulk_density": (0.9, 1.8),  # g/cm³
    "max_rep_cv_pct": 10,
    "mass_recovery": (0.90, 1.05),
    "carbon_recovery": (0.80, 1.10),
    "alpha": 0.05,  # significance level for the statistical checks
    # A low-carbon flag also needs the mean to be at least this far below
    # expected. Tight analyzer replicates can make a 2 % gap "significant",
    # which is real but not worth a rerun.
    "min_drop_pct": 10,
    "standard_tolerance": 0.05,  # ±5 % of the certified value
}


# ── small helpers ─────────────────────────────────────────────────────────
def parse_reps(value) -> list[float]:
    """'1.82;1.79;1.85' -> [1.82, 1.79, 1.85]. Blank -> []."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return []
    out = []
    for part in str(value).replace(",", ";").split(";"):
        part = part.strip()
        if part:
            try:
                out.append(float(part))
            except ValueError:
                pass
    return out


def num(value):
    """Number or None (blank / NaN / text -> None)."""
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) else x


def mean(xs):
    return sum(xs) / len(xs) if xs else None


def cv_pct(xs):
    if len(xs) < 2:
        return None
    m = mean(xs)
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))
    return sd / m * 100 if m else None


def stock_mg_ha(c_g_kg, bulk_density, depth_cm, coarse_frag=0.0):
    """Mg C/ha = g C/kg × BD (g/cm³) × depth (cm) × 0.1 × (1 − coarse fragments)."""
    if c_g_kg is None or not bulk_density or bulk_density <= 0 or not depth_cm or depth_cm <= 0:
        return None
    cf = coarse_frag if coarse_frag and coarse_frag > 0 else 0.0
    return c_g_kg * bulk_density * depth_cm * 0.1 * (1 - cf)


# ── carbon conversion + rule checks for one sample ───────────────────────
def compute_sample(rows: pd.DataFrame, limits=LIMITS) -> tuple[dict, list[dict]]:
    """rows: every fraction row for one sample. Returns (result, flags)."""
    first = rows.iloc[0]
    sid = first["sample_id"]
    flags: list[dict] = []

    def flag(fraction, check, message, value=None):
        flags.append({"sample_id": sid, "fraction": fraction, "check": check,
                      "value": value, "message": message})

    W = num(first.get("total_soil_g"))
    sub = num(first.get("subsample_g"))
    bd = num(first.get("bulk_density_g_cm3"))
    top = num(first.get("depth_top_cm")) or 0.0
    bottom = num(first.get("depth_bottom_cm"))
    depth = bottom - top if bottom is not None else None
    cf = num(first.get("coarse_frag_frac")) or 0.0
    dom_vol = num(first.get("dom_volume_ml"))

    if not W or W <= 0:
        flag("SAMPLE", "MISSING_OR_ZERO", "Soil mass (Part I) is missing or zero.", W)
    if not sub or sub <= 0:
        flag("SAMPLE", "MISSING_OR_ZERO", "Part II soil mass is missing or zero.", sub)
    if not bd or bd <= 0:
        flag("SAMPLE", "MISSING_OR_ZERO", "Bulk density is missing or zero, so no stock is calculated.", bd)
    elif not limits["bulk_density"][0] <= bd <= limits["bulk_density"][1]:
        lo, hi = limits["bulk_density"]
        flag("SAMPLE", "RANGE", f"Bulk density {bd} g/cm³ is outside {lo}–{hi}. "
             "Check for a missing core segment or a data entry error.", bd)
    if not depth or depth <= 0:
        flag("SAMPLE", "MISSING_OR_ZERO", "Depth is missing or zero, so no stock is calculated.", depth)

    by_fraction = {r["fraction"]: r for _, r in rows.iterrows()}
    fpom_mass = num(by_fraction.get("FPOM", {}).get("fraction_mass_g"))
    # Optional: dry FPOM weighed before it was combined with wet FPOM
    dry_mass = num(first.get("dry_fpom_mass_g")) if "dry_fpom_mass_g" in first else None
    if not dry_mass or dry_mass <= 0 or (fpom_mass and dry_mass > fpom_mass):
        dry_mass = None
    # The Part II subsample stands for sub × W / (W − dry FPOM) g of original soil
    sub_equiv = sub * W / (W - (dry_mass or 0.0)) if W and sub and W > (dry_mass or 0.0) else None

    fr = {}
    for key in FRACTIONS:
        row = by_fraction.get(key)
        reps = parse_reps(row["c_reps"]) if row is not None else []
        c_mean = mean(reps)
        cv = cv_pct(reps)
        mass = num(row.get("fraction_mass_g")) if row is not None else None
        proportion = None
        c_g_kg = None

        if not reps:
            flag(key, "MISSING_OR_ZERO", f"No carbon value entered for {key}.")
        elif any(r <= 0 for r in reps):
            flag(key, "MISSING_OR_ZERO", f"A carbon replicate for {key} is zero or negative.",
                 ";".join(map(str, reps)))
        else:
            lo, hi = limits["c_range"][key]
            if not lo <= c_mean <= hi:
                unit = "mg C/L" if key == "DOM" else "% C"
                flag(key, "RANGE", f"{key} mean carbon {c_mean:.3g} is outside {lo}–{hi} ({unit}).", c_mean)
            if cv is not None and cv > limits["max_rep_cv_pct"]:
                flag(key, "REP_CV", f"{key} replicates disagree: CV {cv:.1f} % is above "
                     f"{limits['max_rep_cv_pct']} %. Rerun or drop the outlier.", cv)

        if key == "BULK":
            proportion = 1.0
            if c_mean is not None:
                c_g_kg = c_mean * 10  # % C -> g C/kg
        elif key == "DOM":
            if not dom_vol or dom_vol <= 0:
                flag("DOM", "MISSING_OR_ZERO", "DOM volume is missing or zero.", dom_vol)
            elif c_mean is not None and sub_equiv:
                c_g_kg = (c_mean * dom_vol / 1000) / sub_equiv  # mg/L × L ÷ g = g/kg
        else:
            if not mass or mass <= 0:
                flag(key, "MISSING_OR_ZERO", f"Dry mass for {key} is missing or zero.", mass)
            elif key == "FPOM":
                # Dry part came from the Part I soil, wet part from the subsample.
                # Without the dry mass, share over the Part I soil (exact when the
                # whole Part I residue goes on to Part II).
                if W and dry_mass is not None and sub_equiv:
                    proportion = dry_mass / W + (mass - dry_mass) / sub_equiv
                else:
                    proportion = mass / W if W else None
            elif sub_equiv:
                proportion = mass / sub_equiv
            # % C of the fraction × fraction mass share = g C per kg SOIL
            if c_mean is not None and proportion is not None:
                c_g_kg = c_mean * 10 * proportion

        fr[key] = {"n": len(reps), "reps": reps, "c_mean": c_mean, "cv_pct": cv,
                   "mass_g": mass, "proportion": proportion, "c_g_kg": c_g_kg,
                   "stock_mg_ha": stock_mg_ha(c_g_kg, bd, depth, cf)}

    mass_recovery = None
    if all(fr[k]["proportion"] is not None for k in SOLID):
        mass_recovery = sum(fr[k]["proportion"] for k in SOLID)
        lo, hi = limits["mass_recovery"]
        if not lo <= mass_recovery <= hi:
            flag("SAMPLE", "MASS_RECOVERY", f"Fraction masses add up to {mass_recovery * 100:.1f} % of "
                 f"the soil, outside {lo * 100:.0f}–{hi * 100:.0f} %. Check cup tares and transfers.",
                 mass_recovery)

    carbon_recovery = None
    bulk_c = fr["BULK"]["c_g_kg"]
    if bulk_c and bulk_c > 0:
        for k in PARTS:
            if fr[k]["c_g_kg"] is not None and fr[k]["c_g_kg"] > bulk_c:
                flag(k, "FRACTION_GT_BULK", f"{k} holds {fr[k]['c_g_kg']:.2f} g C/kg soil, more than the "
                     f"bulk soil ({bulk_c:.2f}). Check the fraction mass, and that % C of the fraction "
                     "was converted to a per-kg-soil basis.", fr[k]["c_g_kg"])
        if all(fr[k]["c_g_kg"] is not None for k in PARTS):
            carbon_recovery = sum(fr[k]["c_g_kg"] for k in PARTS) / bulk_c
            lo, hi = limits["carbon_recovery"]
            if not lo <= carbon_recovery <= hi:
                flag("SAMPLE", "C_RECOVERY", f"Fractions add up to {carbon_recovery * 100:.1f} % of bulk "
                     f"carbon, outside {lo * 100:.0f}–{hi * 100:.0f} %.", carbon_recovery)

    result = {"sample_id": sid, "site": first.get("site"), "depth_top_cm": top,
              "depth_bottom_cm": bottom, "fractions": fr,
              "mass_recovery": mass_recovery, "carbon_recovery": carbon_recovery}
    return result, flags


# ── statistical check: is this result lower than expected? ───────────────
def test_below_expected(reps: list[float], expected: float, expected_sd: float | None = None):
    """One-sided test of H0: mean ≥ expected vs H1: mean < expected.

    With 2+ replicates: one-sample t-test on the replicates.
    With 1 value and a historical SD: z-score against the expected mean.
    Returns (p_value, method) or (None, reason) when it can't be tested.

    Note: comparing one group to one expected value is a one-sample t-test.
    A one-way ANOVA with two groups gives the same answer (F = t²) but is
    two-sided, so it can't tell "lower" from "higher" on its own.
    """
    if not reps:
        return None, "no data"
    if len(reps) >= 2:
        if len(set(reps)) == 1:  # identical replicates: no spread to test
            return (0.0 if reps[0] < expected else 1.0), "identical replicates"
        res = stats.ttest_1samp(reps, popmean=expected, alternative="less")
        return float(res.pvalue), f"one-sample t-test (n={len(reps)})"
    if expected_sd and expected_sd > 0:
        z = (reps[0] - expected) / expected_sd
        return float(stats.norm.cdf(z)), "z-score vs historical SD (n=1)"
    return None, "one value and no historical SD"


def low_vs_expected_flags(results: list[dict], expected: pd.DataFrame | None, limits=LIMITS):
    flags, tests = [], []
    if expected is None or expected.empty:
        return flags, tests
    exp = expected.copy()
    for col in ("depth_top_cm", "depth_bottom_cm"):
        exp[col] = pd.to_numeric(exp[col], errors="coerce")
    for res in results:
        for key, f in res["fractions"].items():
            match = exp[(exp["site"].astype(str) == str(res["site"]))
                        & (exp["depth_top_cm"] == res["depth_top_cm"])
                        & (exp["depth_bottom_cm"] == res["depth_bottom_cm"])
                        & (exp["fraction"] == key)]
            if match.empty or not f["reps"]:
                continue
            e = match.iloc[0]
            e_mean, e_sd = num(e["expected_c"]), num(e.get("expected_sd"))
            p, method = test_below_expected(f["reps"], e_mean, e_sd)
            drop_pct = (e_mean - f["c_mean"]) / e_mean * 100 if e_mean else 0.0
            flagged = p is not None and p < limits["alpha"] and drop_pct >= limits["min_drop_pct"]
            tests.append({"sample_id": res["sample_id"], "fraction": key, "n": f["n"],
                          "mean": f["c_mean"], "expected": e_mean, "drop_pct": drop_pct,
                          "p_value": p, "method": method, "flagged": flagged})
            if flagged:
                flags.append({"sample_id": res["sample_id"], "fraction": key, "check": "LOW_VS_EXPECTED",
                              "value": p, "message": f"{key} mean {f['c_mean']:.3g} is {drop_pct:.0f} % below the "
                              f"expected {e_mean:.3g} ({method}, p = {p:.2g}). Check the run and the sample."})
    return flags, tests


# ── check standards across analyzer runs ─────────────────────────────────
def check_standards(standards: pd.DataFrame | None, limits=LIMITS):
    """Per-run recovery of the check standard, plus one-way ANOVA across runs."""
    flags, summary, anova = [], pd.DataFrame(), None
    if standards is None or standards.empty:
        return flags, summary, anova
    for std_id, std in standards.groupby("standard_id"):
        certified = float(std["certified_c"].iloc[0])
        s = (std.groupby("run_id")["measured_c"]
             .agg(n="count", mean="mean", sd="std").reset_index())
        s.insert(0, "standard_id", std_id)
        s["certified_c"] = certified
        s["recovery_pct"] = s["mean"] / certified * 100
        summary = pd.concat([summary, s], ignore_index=True)
        tol = limits["standard_tolerance"]
        for _, r in s.iterrows():
            if abs(r["mean"] / certified - 1) > tol:
                flags.append({"sample_id": r["run_id"], "fraction": std_id, "check": "STANDARD_RECOVERY",
                              "value": r["recovery_pct"], "message": f"Run {r['run_id']}: {std_id} averaged "
                              f"{r['mean']:.3g} vs certified {certified:.3g} ({r['recovery_pct']:.1f} %). "
                              "Recalibrate and rerun the samples from this run."})
        groups = [g["measured_c"].to_numpy() for _, g in std.groupby("run_id") if len(g) >= 2]
        if len(groups) >= 2:
            res = stats.f_oneway(*groups)
            anova = {"standard_id": std_id, "runs": len(groups), "F": float(res.statistic),
                     "p_value": float(res.pvalue)}
            if res.pvalue < limits["alpha"]:
                flags.append({"sample_id": "ALL_RUNS", "fraction": std_id, "check": "STANDARD_DRIFT",
                              "value": float(res.pvalue), "message": f"ANOVA: {std_id} results differ between "
                              f"runs (F = {res.statistic:.1f}, p = {res.pvalue:.2g}). The analyzer drifted or "
                              "one run is off; see the per-run recovery."})
    return flags, summary, anova


# ── pipeline ──────────────────────────────────────────────────────────────
def run(results_csv, expected_csv=None, standards_csv=None, out_dir=None, limits=LIMITS):
    data = pd.read_csv(results_csv)
    expected = pd.read_csv(expected_csv) if expected_csv else None
    standards = pd.read_csv(standards_csv) if standards_csv else None

    results, flags = [], []
    for _, rows in data.groupby("sample_id", sort=False):
        res, f = compute_sample(rows, limits)
        results.append(res)
        flags.extend(f)
    low_flags, tests = low_vs_expected_flags(results, expected, limits)
    flags.extend(low_flags)
    std_flags, std_summary, anova = check_standards(standards, limits)
    flags.extend(std_flags)

    table = pd.DataFrame([
        {"sample_id": r["sample_id"], "site": r["site"], "depth_top_cm": r["depth_top_cm"],
         "depth_bottom_cm": r["depth_bottom_cm"], "fraction": k, "n": f["n"], "c_mean": f["c_mean"],
         "cv_pct": f["cv_pct"], "mass_g": f["mass_g"], "mass_share": f["proportion"],
         "c_g_per_kg_soil": f["c_g_kg"], "stock_mg_ha": f["stock_mg_ha"],
         "mass_recovery": r["mass_recovery"], "carbon_recovery": r["carbon_recovery"]}
        for r in results for k, f in r["fractions"].items()])
    flag_df = pd.DataFrame(flags, columns=["sample_id", "fraction", "check", "value", "message"])
    tests_df = pd.DataFrame(tests)

    if out_dir:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        table.to_csv(out / "carbon_results.csv", index=False)
        flag_df.to_csv(out / "qc_flags.csv", index=False)
        (out / "qc_report.md").write_text(render_report(results, flag_df, tests_df, std_summary, anova))
    return {"results": results, "table": table, "flags": flag_df, "tests": tests_df,
            "standards": std_summary, "anova": anova}


def _f(x, d=2):
    return "—" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.{d}f}"


def render_report(results, flags, tests, std_summary, anova) -> str:
    lines = ["# SOC fractionation QC report", ""]
    flagged = flags["sample_id"].nunique() if not flags.empty else 0
    lines += [f"{len(results)} samples checked, {len(flags)} flags on {flagged} samples or runs.", "",
              "## Carbon by sample", "",
              "| Sample | Bulk g C/kg | Bulk Mg C/ha | POM g C/kg | MAOM g C/kg | Mass recovery | C recovery | Flags |",
              "|---|---|---|---|---|---|---|---|"]
    for r in results:
        f = r["fractions"]
        pom = [f[k]["c_g_kg"] for k in ("FPOM", "OPOM")]
        pom_total = sum(pom) if all(x is not None for x in pom) else None
        n_flags = int((flags["sample_id"] == r["sample_id"]).sum()) if not flags.empty else 0
        pct = lambda x: "—" if x is None else f"{x * 100:.1f} %"
        lines.append(f"| {r['sample_id']} | {_f(f['BULK']['c_g_kg'])} | {_f(f['BULK']['stock_mg_ha'])} | "
                     f"{_f(pom_total)} | {_f(f['MAOM']['c_g_kg'])} | {pct(r['mass_recovery'])} | "
                     f"{pct(r['carbon_recovery'])} | {n_flags or '✓'} |")
    lines += ["", "## Flags", ""]
    if flags.empty:
        lines.append("No flags. All checks passed.")
    else:
        lines += ["| Sample / run | Fraction | Check | What to look at |", "|---|---|---|---|"]
        for _, fl in flags.iterrows():
            lines.append(f"| {fl['sample_id']} | {fl['fraction']} | {fl['check']} | {fl['message']} |")
    if not std_summary.empty:
        lines += ["", "## Check standards", "",
                  "| Standard | Run | n | Mean | Certified | Recovery |", "|---|---|---|---|---|---|"]
        for _, s in std_summary.iterrows():
            lines.append(f"| {s['standard_id']} | {s['run_id']} | {s['n']} | {s['mean']:.3f} | "
                         f"{s['certified_c']:.3f} | {s['recovery_pct']:.1f} % |")
        if anova:
            lines += ["", f"One-way ANOVA across {anova['runs']} runs: F = {anova['F']:.1f}, "
                      f"p = {anova['p_value']:.2g}."]
    if not tests.empty:
        low = tests[tests["drop_pct"] > 0].sort_values("p_value").head(10)
        lines += ["", "## Low-carbon tests (results below expected, lowest p first)", "",
                  "A flag needs p < 0.05 and a drop of at least 10 %.", "",
                  "| Sample | Fraction | n | Mean | Expected | Drop | p (one-sided) | Flagged |",
                  "|---|---|---|---|---|---|---|---|"]
        for _, t in low.iterrows():
            p = "—" if t["p_value"] is None or pd.isna(t["p_value"]) else f"{t['p_value']:.2g}"
            lines.append(f"| {t['sample_id']} | {t['fraction']} | {t['n']} | {t['mean']:.3g} | "
                         f"{t['expected']:.3g} | {t['drop_pct']:.0f} % | {p} | {'yes' if t['flagged'] else 'no'} |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="QC checks for SOC fractionation carbon results.")
    ap.add_argument("--results", required=True, help="Carbon results CSV exported from the lab tracker")
    ap.add_argument("--expected", help="Expected carbon by site, depth and fraction")
    ap.add_argument("--standards", help="Check standard results by analyzer run")
    ap.add_argument("--out", default="qc/output", help="Folder for the report and CSVs")
    args = ap.parse_args(argv)
    out = run(args.results, args.expected, args.standards, args.out)
    flags = out["flags"]
    print(f"{len(out['results'])} samples checked, {len(flags)} flags. Report: {Path(args.out) / 'qc_report.md'}")
    for _, f in flags.iterrows():
        print(f"  {f['sample_id']:<9} {f['fraction']:<10} {f['check']:<17} {f['message']}")


if __name__ == "__main__":
    main()
