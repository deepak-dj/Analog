"""
Script to read and display columns from launch data
"""
import sys
import pandas as pd
sys.path.insert(0, 'app')

from data_processing.load_data import DataLoader

# Initialize loader
loader = DataLoader()

print("=== Reading Launch Data (Summary Sheet) Columns ===\n")

try:
    # Load summary sheet
    df = loader.load_launch_data(sheet_name="Summary")
    print("=============================>>>")
    print(df.columns)
    print(df.head())
except Exception as e:
    print(f"Error: {e}")
    import traceback
    traceback.print_exc()
