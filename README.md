# soc-lab-tracker

Soil Organic Carbon (SOC) sequential fractionation tracker for a lab workflow.
https://aairori2.github.io/soc-lab-tracker/

Try it with made-up data: https://aairori2.github.io/soc-lab-tracker/?demo=1

## Screenshots

> **Placeholders.** Screenshots are not added yet. To make them, open the demo link above, then save
> the landing page, the Overview page and the printable lab report as `docs/screenshots/home.png`,
> `docs/screenshots/overview.png` and `docs/screenshots/report.png`, and remove the comment markers below.

<!--
![Landing page](docs/screenshots/home.png)
![Lab overview with charts](docs/screenshots/overview.png)
![Printable lab report](docs/screenshots/report.png)
-->

## Overview

`soc-lab-tracker` is a web app for tracking the SOC sequential fractionation protocol across five fractions:

- Free POM (FPOM), the dry and wet separations combined into one cup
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
- Landing page with three entry points: log samples, see progress, print a report.
- Lab overview with one headline figure (samples in progress), three smaller figures and charts.
- Printable lab report with carbon stock and QC results for every sample with results.
- Demo mode with 40 made-up Sandhills samples, for showing the app without real data.

## Screens

- **Landing page.** The first screen. It names the app, says what it does, shows a one-line lab status, and has large buttons to log a sample, open the overview or print a report.
- **Top bar and sidebar.** The top bar holds the logo at upper left (it goes back to the landing page), the sync status, light or dark mode, and a round profile button at upper right. The profile menu has export and backup and the lab report; the app has no accounts, so it says so, and nothing about sign-in or sync changed. The pages sit in a sidebar down the left side as a thin strip of lab icons (beaker for Home, microscope for Overview, flask for Projects, clipboard for Today, timer for Timeline, test tubes for Samples, tray for Export, notebook for Protocol). Hovering over the strip slides it out to show the page names. Tabbing to it with the keyboard opens it too, and on a touch screen the menu button at its top opens it. The icons are simple inline SVG drawn for this app, with no icon library.
- **Projects.** Each sample can belong to a project, picked in the New sample and Edit forms. The Projects page shows one card per project with its sample count, how many are done, the average share of protocol steps finished, where the samples are in the protocol, and how many passed or were flagged by QC. Each project has its own icon (soil core, beaker, flask, test tubes, microscope, plant, water, field site or soil layers) and color, chosen when the project is made or edited, and the badge shows on the card, in the overview filter, next to each sample in the list and on the sample page. Samples with no project are listed under Unassigned. Renaming a project or changing its icon or color updates every sample in it.
- **Project filter.** The overview has a project menu at the top, set to All projects by default. Picking a project limits the headline numbers, the charts, the review list and the lab report to that project, and the report names the project in its header.
- **Background.** Faint, evenly spaced contour lines in the style of a topographic map of dunes sit behind the landing page, drawn as inline SVG in the brand green at low strength and fading out toward the top. It is fainter behind the overview and Projects pages, hidden on the working pages, and left out of print.
- **Overview charts.** Drawn as plain inline SVG and HTML, with no chart library, so they work on GitHub Pages. All three use data the app already stores:
  - **QC results:** a donut of samples that passed every check against samples flagged for review.
  - **Samples completed per week:** the last 12 weeks, counted from each sample's completion date.
  - **Carbon by fraction:** g C per kg soil for FPOM, DOM, OPOM and MAOM across the 8 most recent samples with results, with a small table of the averages and each fraction's share.

## Demo mode

Add `?demo=1` to the address to load 40 made-up samples from five Sandhills sites, split across three made-up projects (Sandhills SOC fractionation, Grazing exclosure study, and Meadow and blowout restoration), at every stage of the protocol: 18 done with carbon results, the rest spread from received to analysis. Three of the finished samples are set up to fail one QC check each (replicate CV, carbon recovery and mass recovery), so the review list and the donut have something to show.

Demo mode never reads from or writes to Supabase or the saved localStorage records, and starts no live sync. Changes made in demo mode stay in the browser tab and are gone on reload. A banner at the top says demo mode is on, and every demo sample has an ID starting with `DEMO-`. The values are generated in `buildDemoSamples()` in `index.html` and are not real measurements.

## How projects are stored

The project name and its icon and color are saved on each sample, inside the same record as the rest of the sample, so they sync through Supabase with no new column or table. Old samples without a project show as Unassigned. The list of projects is also kept in the browser (localStorage key `soc_projects_v1`), so a project made before any sample is added to it is only on that computer until a sample uses it. CSV export has a `project` column.

## Branding

The product name, lab name and report footer are placeholders in `BRAND` near the top of the script in `index.html`. The brand color is the `--brand` variables in the CSS, a dark forest green (`#1f5a3f` in light mode, `#3a7d5a` in dark mode, both with white text at accessible contrast). Chart series colors are the four `--series-*` variables, one set per mode, checked for color-blind separation. The logo mark is the `i-logo` symbol, a soil core with horizons, also used in the lab report as `LOGO_SVG`. Change those to rebrand; nothing else depends on them.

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
