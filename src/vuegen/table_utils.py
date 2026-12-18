"""Reading tabular data using pandas."""

import pandas as pd

from . import report as r

# Mapping of file extensions to read functions
read_function_mapping = {
    r.DataFrameFormat.CSV.value_with_dot: pd.read_csv,
    r.DataFrameFormat.PARQUET.value_with_dot: pd.read_parquet,
    r.DataFrameFormat.TXT.value_with_dot: pd.read_table,
    r.DataFrameFormat.XLS.value_with_dot: pd.read_excel,
    r.DataFrameFormat.XLSX.value_with_dot: pd.read_excel,
}


def get_sheet_names(
    file_path: str,
) -> list[str]:
    """Get the sheet names of an Excel file.

    Parameters
    ----------
    file_path : str
        Path to the Excel file.

    Returns
    -------
    list[str]
        List of sheet names.

    Raises
    ------
    ImportError
        If the Excel engine needed to read the file is not installed.
    ValueError
        If the file cannot be read as an Excel workbook.
    FileNotFoundError
        If the file does not exist.
    """
    try:
        return pd.ExcelFile(file_path).sheet_names
    except ImportError as e:
        raise ImportError(
            f"Could not read the sheet names of Excel file '{file_path}': a "
            f"required Excel engine is missing ({e}). Install it, for example "
            "with `pip install openpyxl` for .xlsx files or `pip install xlrd` "
            "for .xls files."
        ) from e
    except FileNotFoundError as e:
        raise FileNotFoundError(f"Excel file '{file_path}' was not found.") from e
    except ValueError as e:
        raise ValueError(
            f"Could not read '{file_path}' as an Excel file: {e}. "
            "Check that it is a valid .xls or .xlsx workbook."
        ) from e
