"""
Test script to load and display launch data
"""
import sys
sys.path.insert(0, 'app')

from data_processing.load_data import DataLoader

# Initialize loader
loader = DataLoader()

print("=== Loading Launch Data (Summary Sheet) ===\n")

try:
    # Load summary sheet
    df = loader.load_launch_data(sheet_name="Summary")
    
    print(f"Shape: {df.shape}")
    print(f"Columns: {df.columns.tolist()}\n")
    
    print("First 5 rows:")
    print(df.head())
    
    print("\n\nColumn Info:")
    print(df.info())
    
except Exception as e:
    print(f"Error: {e}")
