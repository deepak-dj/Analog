import sys
import os
import pandas as pd

# Usage: python scripts/inspect_saved.py [filename]
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAVED_DIR = os.path.join(BASE_DIR, 'saved_output')

filename = sys.argv[1] if len(sys.argv) > 1 else 'analog_results_20260106_161526.xlsx'
file_path = os.path.join(SAVED_DIR, filename)

if not os.path.exists(file_path):
    print(f"File not found: {file_path}")
    sys.exit(1)

print(f"Inspecting: {file_path}\n")

df = pd.read_excel(file_path, sheet_name=0)
print('Columns:')
for c in df.columns:
    print(' -', c)

# fixed-suffixed columns
fixed_excel_cols = [c for c in df.columns if isinstance(c, str) and c.lower().endswith('_fixed')]
print('\n_fixed columns:')
for c in fixed_excel_cols:
    print(' -', c)

# detect flag-like columns
flag_candidates = []
for col in df.columns:
    if '_' not in str(col):
        continue
    try:
        nums = pd.to_numeric(df[col], errors='coerce').dropna().unique()
        allowed = set([0.0, 0.5, 1.0])
        if len(nums) == 0:
            continue
        if set([float(x) for x in nums]) <= allowed:
            flag_candidates.append(col)
    except Exception:
        continue

print('\nFlag-like columns:')
for c in flag_candidates:
    print(' -', c)

# group flag columns by prefix
flag_groups = {}
for col in flag_candidates:
    prefix, _, suffix = col.partition('_')
    flag_groups.setdefault(prefix, []).append((col, suffix))

print('\nFlag groups (prefix -> [cols]):')
for prefix, lst in flag_groups.items():
    print(' -', prefix, '->', [p for p in lst])

# try to locate USA Net sales columns
candidates = [c for c in df.columns if isinstance(c, str) and 'usa' in c.lower() and 'sales' in c.lower()]
print('\nUSA Net Sales candidate columns:')
for c in candidates:
    print(' -', c)

# Show sample rows for sales and related flags
print('\nSample rows (first 10) for sales-related columns and any flag group that looks related:')
related_cols = set()
for c in df.columns:
    if isinstance(c, str) and any(k in c.lower() for k in ('usa', 'sales', 'net sales')):
        related_cols.add(c)
for prefix in flag_groups:
    if any(k in prefix.lower() for k in ('sales', 'usa', 'date', 'launch')):
        for c, s in flag_groups[prefix]:
            related_cols.add(c)

related_cols = [c for c in df.columns if c in related_cols]
print(related_cols)
print(df[related_cols].head(10).to_string())
