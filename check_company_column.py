"""
Check the exact column name for Company in the Excel file
"""
import sys
sys.path.insert(0, 'app')

from data_processing.load_data import DataLoader

loader = DataLoader()

try:
    df = loader.load_launch_data(sheet_name="Summary")
    
    print("All columns in the Excel file:")
    for i, col in enumerate(df.columns, 1):
        print(f"{i}. '{col}'")
    
    print("\n\nSearching for 'company' related columns:")
    for col in df.columns:
        if 'company' in col.lower():
            print(f"Found: '{col}'")
            print(f"First 10 unique values: {df[col].dropna().unique()[:10].tolist()}")
            
except Exception as e:
    print(f"Error: {e}")
    import traceback
    traceback.print_exc()
