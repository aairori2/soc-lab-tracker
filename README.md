# soc-lab-tracker

Soil Organic Carbon (SOC) sequential fractionation tracker for a lab workflow.
https://aairori2.github.io/soc-lab-tracker/

## Overview

`soc-lab-tracker` is a web app for tracking the SOC sequential fractionation protocol across five fractions:

- Dry Free POM (FPOM)
- Wet Free POM (FPOM)
- Dissolved Organic Matter (DOM)
- Occluded Particulate Organic Matter (OPOM)
- Mineral-Associated Organic Matter (MAOM)

It helps manage sample status, protocol progress, timestamps, notes, and exports for lab reporting and analysis.

## Features

- Track samples through the full SOC fractionation workflow.
- Monitor progress across protocol steps and fractions.
- Store and sync data with Supabase.
- Fallback to localStorage for offline access.
- Export data for analysis and reporting.
- View protocol references and sample details in the browser.

## Branding

The product name, lab name and report footer are placeholders in `BRAND` near the top of the script in `index.html`. The brand color is the four `--brand` variables in the CSS (one set for dark mode, one for light). The logo mark is the `i-logo` symbol. Change those to rebrand; nothing else depends on them.

## Data Source

The app is connected to Supabase for backend storage and uses browser localStorage as a fallback when network access is unavailable.

## Deployment

This project is designed to run as a static site, such as GitHub Pages.

## Notes

- The app is intended for lab use and workflow tracking.
- Data is organized around sample IDs and per-step protocol completion.
- The UI includes dashboard, today, timeline, samples, export, and protocol views.

## Carbon results and QC checks

After freeze-drying and carbon analysis, each sample gets a **Carbon Results** panel (open a sample, scroll below the protocol steps). It turns analyzer output into carbon stock and flags results that need a second look. The same checks run in batch from a small Python pipeline.

### 1. From % C to carbon stock

Inputs: dry mass of each fraction, % C for each fraction and the bulk soil (replicates separated by commas), DOM in mg C/L, bulk density and depth. The Part I and Part II soil weights (steps 1 and 8), DOM volume (step 18) and the OPOM/MAOM cup tares (steps 28 and 27) come from the protocol steps and show in Carbon Results, where they can be edited.

| Step | Formula |
|---|---|
| Bulk soil, g C/kg | % C × 10 |
| Fraction share of the soil | fraction dry mass ÷ soil mass it came from |
| Fraction, g C/kg **soil** | fraction % C × 10 × fraction share |
| DOM, g C/kg soil | mg C/L × L ÷ g soil |
| Stock, Mg C/ha | g C/kg × bulk density (g/cm³) × depth (cm) × 0.1 × (1 − coarse fragments) |

Two details matter:

- **% C of a fraction is not carbon in the soil.** MAOM at 2.1 % C is about 2.2 g C/kg soil once you weight it by how much of the soil is MAOM, not 21. Graphing % C of the fraction makes MAOM look richer than the bulk soil.
- **One FPOM.** Dry and wet FPOM are separated by different methods but combined and analyzed together, so FPOM has one dry mass and one % C.
- **The Part II subsample.** Dry FPOM is removed from the whole 20 g, then 10 g of what is left goes on. So that 10 g stands for 10 × 20 ÷ (20 − dry FPOM mass) g of original soil, and DOM, OPOM and MAOM are scaled to that. If the dry FPOM mass before combining is entered (optional), the FPOM share is exact: dry ÷ 20 + wet ÷ that scaled soil. If it is left blank, FPOM is shared over the Part I soil, which is exact when all the Part I soil goes on to Part II and slightly understates the wet part when only a subsample does. The app says so when that happens.

### 2. Checks

| Check | What it catches | Default |
|---|---|---|
| `MISSING_OR_ZERO` | a blank or 0 typed for a value (like a missing core segment entered as 0) | any value ≤ 0 |
| `RANGE` | % C or bulk density outside a plausible range | e.g. MAOM 0.1–10 % C, BD 0.9–1.8 g/cm³ |
| `REP_CV` | replicates that disagree | CV > 10 % |
| `MASS_RECOVERY` | fractions don't add back to the soil (wrong tare, lost transfer) | 90–105 % |
| `FRACTION_GT_BULK` | one fraction holds more carbon than the whole soil | — |
| `C_RECOVERY` | fractions don't add back to bulk carbon | 80–110 % |
| `LOW_VS_EXPECTED` | carbon significantly below what that site, depth and fraction usually has | one-sided t-test p < 0.05 **and** ≥ 10 % below expected |
| `STANDARD_RECOVERY` | a check standard off its certified value in one run | ± 5 % |
| `STANDARD_DRIFT` | check standard results that differ between analyzer runs | one-way ANOVA p < 0.05 |

Why these tests: comparing one sample's replicates to one expected value is a one-sample t-test, run one-sided because only "too low" matters here. (A two-group ANOVA gives the same p-value, but two-sided.) ANOVA earns its place on the check standard, where it compares several runs at once and catches instrument drift. The 10 % minimum drop is there because tight analyzer replicates can make a 2 % gap "significant", which is real but not worth a rerun.

The app shows the rule-based flags live as results are entered. The statistical checks need site history and run data, so they live in the pipeline.

### 3. Run the pipeline

```bash
pip install -r qc/requirements.txt
python qc/soc_qc.py --results qc/sample_data/results.csv \
  --expected qc/sample_data/expected.csv \
  --standards qc/sample_data/check_standards.csv \
  --out qc/output
```

Input is the **CSV — Carbon Results** export from the Export tab. `expected.csv` holds expected carbon by site, depth and fraction (the sample values are placeholders; replace them with your site history). `check_standards.csv` holds check standard results by analyzer run. Output: `qc_report.md`, `qc_flags.csv` and `carbon_results.csv`.

The sample data has one error planted in each sample, so the report walks through every check:

| Sample | Planted problem | Flags |
|---|---|---|
| S01 | none | ✓ |
| S02 | MAOM carbon 42 % below expected | `LOW_VS_EXPECTED` (bulk is 2 % low with p < 0.05, and is correctly not flagged) |
| S03 | one bulk replicate far off | `REP_CV`, then `C_RECOVERY` because the outlier inflates bulk carbon |
| S04 | OPOM cup gross weight typed as the fraction mass | `MASS_RECOVERY`, `FRACTION_GT_BULK`, `C_RECOVERY` |
| S05 | bulk density entered as 0 | `MISSING_OR_ZERO`, no stock reported |
| Run R3 | analyzer reading ~7 % low | `STANDARD_RECOVERY`, `STANDARD_DRIFT` |

### 4. Tests

```bash
node --test tests/carbon.test.js   # app formulas and flags
python -m pytest qc/tests          # pipeline, on the sample data
```

Formulas and default limits are kept the same in `carbon.js` (app) and `qc/soc_qc.py` (pipeline); both test suites check the same worked example.

Known limits: with many samples and fractions, about 1 in 20 tests will come out "significant" by chance at p < 0.05, which is one reason the 10 % minimum drop is there. The plausible ranges are set for sandy Nebraska soils and should be tuned for other soils.
