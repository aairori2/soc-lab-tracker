import pandas as pd

#Bulk density range limits (1.2 - 1.4 g/cm3)
bd_low = 1.2
bd_high = 1.4

#Data load
pd.read_csv
df = pd.read_csv('qc/sample_bulk_density.csv')

#Convert column to number
pd.to_numeric(df['bulk_density_g_cm3'], errors='coerce')
df['bulk_density_g_cm3'] = pd.to_numeric(df['bulk_density_g_cm3'], errors = 'coerce')
print(df)

#BD QC Check function (Blank, too low, too high, normal)
def check_bulk_density(value):
    if pd.isna(value):
        return "FLAG","missing or non-numeric"
    elif value<bd_low:
        return "FLAG",f"{value} below {bd_low}"
    elif value>bd_high:
        return "FLAG",f"{value} above {bd_high}"
    else:
        return "PASS", ""

#creating two new columns for the qc checks
results = df['bulk_density_g_cm3'].apply(check_bulk_density)
df['qc_flag'] = results.str[0]
df['qc_reason'] = results.str[1]
print(df)

#save new qc check table
df.to_csv('qc/tests/soil_checked.csv')



