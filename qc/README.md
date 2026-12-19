## Bulk Density QC Checker

This exercise utilizes `qc/sample_bulk_density.csv` data which is a made-up data exclusively for this project

`qc/bulk_density_check.py` is a python script I wrote to detect bulk density that deviate from our expected sample values of 1.2 - 1.4 g/cm3

The script will automatically PASS or FLAG problematic samples under following conditions:
  - bd values <1.2 = SAMPLE VALUE below 1.2
  - bd values >1.4 = SAMPLE VALUE above 1.4
  - missing bd values = missing or non numeric
The checker will PASS any sample with 1.2 and 1.4 exact value

This script can be run directly in the terminal through the `soc-lab-tracker` directory:
`python qc/bulk_density_check.py`

The finished product of this script can be found on the output path on `qc/tests/soil_checked.csv` which highlight the functions of the script, flagged sample, and their reasoning
