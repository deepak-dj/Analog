"""
Data loading module for reading Excel files with analog data
"""
import pandas as pd
import os
from typing import Optional, Dict
from pathlib import Path


class DataLoader:
    """Class to handle loading data from Excel files"""
    
    def __init__(self, data_dir: Optional[str] = None):
        """
        Initialize DataLoader
        
        Args:
            data_dir: Path to data directory. If None, uses default app/data
        """
        if data_dir is None:
            # Default to app/data directory (data_processing is inside app)
            self.data_dir = Path(__file__).parent.parent / "data"
        else:
            self.data_dir = Path(data_dir)
        
        # Specific paths for launch and LOE data
        self.launch_dir = self.data_dir / "launch"
        self.loe_dir = self.data_dir / "loe"
    
    def load_launch_data(self, sheet_name: str = "Summary") -> pd.DataFrame:
        """
        Load launch data from Excel file
        
        Args:
            sheet_name: Name of the sheet to read (default: "Summary")
            
        Returns:
            DataFrame with launch data
        """
        # Look for Excel files in launch directory
        if not self.launch_dir.exists():
            raise FileNotFoundError(f"Launch data directory not found: {self.launch_dir}")
        
        excel_files = list(self.launch_dir.glob("*.xlsx"))
        
        if not excel_files:
            raise FileNotFoundError(f"No Excel files found in {self.launch_dir}")
        
        # Use first Excel file found (Analog Library repository.xlsx)
        launch_file = excel_files[0]
        
        print(f"Loading launch data from: {launch_file}")
        
        try:
            # Read with header starting at row 3 (index 2), skip first column (column B onwards)
            df = pd.read_excel(launch_file, sheet_name=sheet_name, header=2, usecols="B:ZZ")
            print(f"Loaded {len(df)} rows from sheet '{sheet_name}'")
            return df
        except Exception as e:
            raise Exception(f"Error loading data from {launch_file}, sheet '{sheet_name}': {str(e)}")
    
    def load_loe_data(self, sheet_name: Optional[str] = None) -> pd.DataFrame:
        """
        Load LOE data from Excel file
        
        Args:
            sheet_name: Name of the sheet to read. If None, reads first sheet
            
        Returns:
            DataFrame with LOE data
        """
        if not self.loe_dir.exists():
            raise FileNotFoundError(f"LOE data directory not found: {self.loe_dir}")
        
        excel_files = list(self.loe_dir.glob("*.xlsx"))
        
        if not excel_files:
            raise FileNotFoundError(f"No Excel files found in {self.loe_dir}")
        
        # Use first Excel file found (Analog_Library_DB.v5.xlsx)
        file_path = excel_files[0]
        
        print(f"Loading LOE data from: {file_path}")
        
        try:
            if sheet_name:
                df = pd.read_excel(file_path, sheet_name=sheet_name)
            else:
                df = pd.read_excel(file_path)
            
            print(f"Loaded {len(df)} rows")
            return df
        except Exception as e:
            raise Exception(f"Error loading LOE data from {file_path}: {str(e)}")
    
    def get_available_sheets(self, data_type: str = "launch") -> list:
        """
        Get list of available sheets in an Excel file
        
        Args:
            data_type: Type of data - "launch" or "loe" (default: "launch")
            
        Returns:
            List of sheet names
        """
        if data_type == "launch":
            target_dir = self.launch_dir
        elif data_type == "loe":
            target_dir = self.loe_dir
        else:
            raise ValueError(f"Invalid data_type: {data_type}. Must be 'launch' or 'loe'")
        
        if not target_dir.exists():
            raise FileNotFoundError(f"Data directory not found: {target_dir}")
        
        excel_files = list(target_dir.glob("*.xlsx"))
        
        if not excel_files:
            raise FileNotFoundError(f"No Excel files found in {target_dir}")
        
        file_path = excel_files[0]
        
        try:
            xl_file = pd.ExcelFile(file_path)
            return xl_file.sheet_names
        except Exception as e:
            raise Exception(f"Error reading sheets from {file_path}: {str(e)}")
    
    def get_column_info(self, df: pd.DataFrame) -> Dict:
        """
        Get information about DataFrame columns
        
        Args:
            df: DataFrame to analyze
            
        Returns:
            Dictionary with column information
        """
        return {
            "columns": df.columns.tolist(),
            "dtypes": df.dtypes.to_dict(),
            "shape": df.shape,
            "missing_values": df.isnull().sum().to_dict()
        }


# Convenience functions
def load_launch_summary() -> pd.DataFrame:
    """Load launch summary data"""
    loader = DataLoader()
    return loader.load_launch_data(sheet_name="Summary")


def load_loe_data(sheet_name: Optional[str] = None) -> pd.DataFrame:
    """Load LOE data"""
    loader = DataLoader()
    return loader.load_loe_data(sheet_name=sheet_name)


if __name__ == "__main__":
    # Test the data loader
    loader = DataLoader()
    
    print("=== Testing Launch Data ===")
    print("\nAvailable sheets in launch file:")
    try:
        sheets = loader.get_available_sheets(data_type="launch")
        for i, sheet in enumerate(sheets):
            print(f"  {i+1}. {sheet}")
    except Exception as e:
        print(f"Error: {e}")
    
    print("\nLoading launch data (Summary sheet):")
    try:
        df = loader.load_launch_data(sheet_name="Summary")
        info = loader.get_column_info(df)
        print(f"Shape: {info['shape']}")
        print(f"Columns ({len(info['columns'])}):")
        for col in info['columns'][:10]:
            print(f"  - {col}")
        if len(info['columns']) > 10:
            print(f"  ... and {len(info['columns']) - 10} more")
        print(f"\nFirst 3 rows:")
        print(df.head(3))
    except Exception as e:
        print(f"Error: {e}")
    
    print("\n\n=== Testing LOE Data ===")
    print("\nAvailable sheets in LOE file:")
    try:
        sheets = loader.get_available_sheets(data_type="loe")
        for i, sheet in enumerate(sheets):
            print(f"  {i+1}. {sheet}")
    except Exception as e:
        print(f"Error: {e}")
