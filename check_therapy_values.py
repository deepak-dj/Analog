"""Check what values exist in Therapy area column"""
import pandas as pd
import os

# Load the Excel file
base_dir = os.path.dirname(os.path.abspath(__file__))
excel_path = os.path.join(base_dir, 'app', 'data', 'launch', 'Analog Launch Library repository.xlsx')

print(f"Loading Excel from: {excel_path}")
print(f"File exists: {os.path.exists(excel_path)}")

try:
    df = pd.read_excel(excel_path, sheet_name='Summary', header=2, usecols='B:ZZ')
    print(f"\nTotal rows: {len(df)}")
    print(f"Total columns: {len(df.columns)}")
    
    # Check if Therapy area column exists
    therapy_cols = [col for col in df.columns if 'therapy' in col.lower()]
    print(f"\nColumns with 'therapy' in name: {therapy_cols}")
    
    if 'Therapy area' in df.columns:
        print(f"\n'Therapy area' column found!")
        
        # Get all values including NaN
        all_values = df['Therapy area'].tolist()
        print(f"Total values (including NaN): {len(all_values)}")
        
        # Get unique values excluding NaN
        unique_values = df['Therapy area'].dropna().unique().tolist()
        print(f"\nUnique non-null values: {len(unique_values)}")
        print(f"Values: {sorted([str(v) for v in unique_values if v != ''])}")
        
        # Check specifically for Oncology
        oncology_rows = df[df['Therapy area'].str.contains('Oncology', case=False, na=False)]
        print(f"\nRows containing 'Oncology': {len(oncology_rows)}")
        
        # Show exact unique values
        print("\n=== All unique Therapy area values ===")
        for i, val in enumerate(sorted([str(v) for v in unique_values if v != '']), 1):
            print(f"{i}. '{val}'")
    else:
        print(f"\n'Therapy area' column NOT FOUND!")
        print(f"Available columns: {df.columns.tolist()[:10]}...")
        
except Exception as e:
    print(f"Error: {e}")
    import traceback
    traceback.print_exc()
