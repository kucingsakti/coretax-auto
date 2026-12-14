"""Data handling utilities for JSON and XLSX"""

import json
from pathlib import Path
from datetime import date, datetime
from typing import Any, Dict, List, Tuple
import pandas as pd
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from src.utils.logger import log
from src.core.config import config
from src.utils.excel_io import read_excel_text


class DataHandler:
    """Handles data export to JSON and XLSX formats"""

    def __init__(self):
        """Initialize data handler"""
        self.data_dir = Path("data")
        self.json_dir = self.data_dir / "json"
        self.xlsx_dir = self.data_dir / "xlsx"
        self.pdf_dir = self.data_dir / "pdf"

        # Create directories
        for dir_path in [self.json_dir, self.xlsx_dir, self.pdf_dir]:
            dir_path.mkdir(parents=True, exist_ok=True)

    def save_json(self, data: Any, filename: str = None) -> str:
        """
        Save data to JSON file

        Args:
            data: Data to save
            filename: Custom filename (auto-generated if not provided)

        Returns:
            str: Path to saved file
        """
        try:
            if filename is None:
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                filename = f"coretax_data_{timestamp}.json"

            filepath = self.json_dir / filename

            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(
                    data,
                    f,
                    indent=config.get('export.json_indent', 2),
                    ensure_ascii=False
                )

            log.info(f"Data saved to JSON: {filepath}")
            return str(filepath)

        except Exception as e:
            log.error(f"Error saving JSON: {e}")
            raise

    def save_xlsx(self, data: List[Dict], filename: str = None, sheet_name: str = None) -> str:
        """
        Save data to XLSX file

        Args:
            data: List of dictionaries to save
            filename: Custom filename (auto-generated if not provided)
            sheet_name: Sheet name (default from config)

        Returns:
            str: Path to saved file
        """
        try:
            if filename is None:
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                filename = f"coretax_data_{timestamp}.xlsx"

            filepath = self.xlsx_dir / filename

            if sheet_name is None:
                sheet_name = config.get('export.xlsx_sheet_name', 'CoreTax Data')

            # Convert to DataFrame
            df = pd.DataFrame(data)
            
            # Sanitize column names for Excel compatibility
            # Excel doesn't allow certain characters in column names
            def sanitize_column_name(col):
                if not isinstance(col, str):
                    col = str(col)
                # Replace invalid characters
                invalid_chars = ['[', ']', ':', '*', '?', '/', '\\']
                for char in invalid_chars:
                    col = col.replace(char, '_')
                # Ensure column name is not empty
                if not col or col.strip() == '':
                    col = 'Column'
                return col
            
            df.columns = [sanitize_column_name(col) for col in df.columns]
            log.debug(f"Sanitized column names: {list(df.columns)}")

            # Save to Excel with formatting
            with pd.ExcelWriter(filepath, engine='openpyxl') as writer:
                df.to_excel(writer, sheet_name=sheet_name, index=False)

                # Auto-adjust column widths
                worksheet = writer.sheets[sheet_name]
                for idx, col in enumerate(df.columns):
                    # Handle columns beyond Z (AA, AB, etc.)
                    if idx < 26:
                        col_letter = chr(65 + idx)
                    else:
                        col_letter = chr(64 + idx // 26) + chr(65 + idx % 26)
                    
                    try:
                        max_length = max(
                            df[col].astype(str).apply(len).max(),
                            len(str(col))
                        )
                        worksheet.column_dimensions[col_letter].width = min(max_length + 2, 50)
                    except Exception as e:
                        log.debug(f"Could not set width for column {col_letter}: {e}")

            log.info(f"Data saved to XLSX: {filepath}")
            return str(filepath)

        except Exception as e:
            log.error(f"Error saving XLSX: {e}")
            raise

    def save_xlsx_sheets(self, sheets: Dict[str, Tuple[List[Tuple[str, str]], List[Dict]]], filename: str) -> str:
        """Write one sheet per entry: {sheet name: ([(key, header), ...], rows)}; return the path.

        Text stays text (control characters Excel rejects are removed, and a leading
        "=" is never a formula), dates are Excel dates, numbers stay numbers.
        """
        filepath = self.xlsx_dir / filename
        wb = Workbook()
        wb.remove(wb.active)
        bold = Font(bold=True)
        for name, (columns, rows) in sheets.items():
            ws = wb.create_sheet(title=name)
            widths = []
            for col, (_, header) in enumerate(columns, start=1):
                ws.cell(row=1, column=col, value=header).font = bold
                widths.append(len(header))
            for r, row in enumerate(rows, start=2):
                for col, (key, _) in enumerate(columns, start=1):
                    value = row.get(key)
                    if value is None:
                        continue
                    cell = ws.cell(row=r, column=col)
                    if isinstance(value, str):
                        value = ILLEGAL_CHARACTERS_RE.sub("", value)
                        cell.value = value
                        cell.data_type = "s"
                    elif isinstance(value, date):  # datetime included: it is a date subclass
                        fmt = "dd-mm-yyyy hh:mm:ss" if isinstance(value, datetime) else "dd-mm-yyyy"
                        cell.value = value
                        cell.number_format = fmt
                        value = fmt
                    elif isinstance(value, (bool, int, float)):
                        cell.value = value
                    else:
                        value = ILLEGAL_CHARACTERS_RE.sub("", str(value))
                        cell.value = value
                        cell.data_type = "s"
                    widths[col - 1] = max(widths[col - 1], len(str(value)))
            for col, width in enumerate(widths, start=1):
                ws.column_dimensions[get_column_letter(col)].width = min(width + 2, 50)
            ws.freeze_panes = "A2"
        wb.save(filepath)
        log.info(f"Data saved to XLSX: {filepath}")
        return str(filepath)

    def load_json(self, filepath: str) -> Any:
        """
        Load data from JSON file

        Args:
            filepath: Path to JSON file

        Returns:
            Any: Loaded data
        """
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)
            log.info(f"Data loaded from JSON: {filepath}")
            return data
        except Exception as e:
            log.error(f"Error loading JSON: {e}")
            raise

    def load_xlsx(self, filepath: str, sheet_name: str = None) -> List[Dict]:
        """
        Load data from XLSX file

        Args:
            filepath: Path to XLSX file
            sheet_name: Sheet name to load (first sheet if not specified)

        Returns:
            List[Dict]: Loaded data as list of dictionaries
        """
        try:
            df = pd.read_excel(filepath, sheet_name=sheet_name or 0)
            data = df.to_dict('records')
            log.info(f"Data loaded from XLSX: {filepath}")
            return data
        except Exception as e:
            log.error(f"Error loading XLSX: {e}")
            raise

    def get_pdf_path(self, filename: str) -> str:
        """
        Get path for PDF file

        Args:
            filename: PDF filename

        Returns:
            str: Full path for PDF
        """
        return str(self.pdf_dir / filename)

    def merge_xlsx_files(self, file_paths: List[str], output_filename: str) -> str:
        """
        Merge multiple XLSX files into one

        Args:
            file_paths: List of paths to XLSX files
            output_filename: Filename for the merged file

        Returns:
            str: Path to the merged file
        """
        try:
            if not file_paths:
                log.warning("No files to merge")
                return None

            all_dfs = []
            for fp in file_paths:
                try:
                    df = read_excel_text(fp)
                    all_dfs.append(df)
                except Exception as e:
                    log.error(f"Error reading {fp} for merge: {e}")

            if not all_dfs:
                log.error("No valid dataframes to merge")
                return None

            # Concatenate all dataframes
            merged_df = pd.concat(all_dfs, ignore_index=True)

            # Trim whitespace for all string columns
            for col in merged_df.columns:
                if pd.api.types.is_string_dtype(merged_df[col]):
                    merged_df[col] = merged_df[col].apply(
                        lambda value: value.strip() if isinstance(value, str) else value
                    )

            # Prefix apostrophe for specific identifier columns
            target_columns = [
                "NPWP Pembeli / Identitas lainnya",
                "Nomor Faktur Pajak",
            ]
            for col in target_columns:
                if col in merged_df.columns:
                    def format_value(value):
                        if pd.isna(value):
                            return value
                        text = str(value).strip()
                        if text == "":
                            return text
                        if text.startswith("'"):
                            return text
                        return f"'{text}"

                    merged_df[col] = merged_df[col].apply(format_value)

            # Save merged file
            save_path = self.xlsx_dir / output_filename
            merged_df.to_excel(save_path, index=False)
            
            log.info(f"Merged {len(file_paths)} files into {save_path}")
            return str(save_path)

        except Exception as e:
            log.error(f"Error merging files: {e}")
            raise
