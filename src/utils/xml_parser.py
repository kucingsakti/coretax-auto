import os
import pandas as pd
from typing import List, Dict, Optional
from src.utils.logger import log


def _parse_line_no(value) -> Optional[int]:
    """Parse Excel line number into positive int (1-based)."""
    try:
        if pd.isna(value):
            return None

        if isinstance(value, float):
            if not value.is_integer():
                return None
            parsed = int(value)
        else:
            parsed = int(str(value).strip())

        if parsed < 1:
            return None

        return parsed
    except (ValueError, TypeError):
        return None


def parse_xml_errors(excel_path: str, xml_path: str) -> List[Dict]:
    """
    Parse XML file based on 'Line No' from Excel error log.

    Args:
        excel_path: Path to the Excel file containing error logs.
        xml_path: Path to the XML file to be parsed.

    Returns:
        List of dictionaries containing parsed data.
    """
    results = []

    try:
        # 1. Load Excel and filter
        log.info(f"Loading Excel file: {excel_path}")
        df = pd.read_excel(excel_path)

        # Ensure required columns exist
        required_cols = ["Line No", "Keterangan"]
        if not all(col in df.columns for col in required_cols):
            log.error(f"Excel file missing required columns: {required_cols}")
            return []

        # Filter for 'NITKU' errors
        # Make case-insensitive and handle NaN
        filtered_df = df[
            df["Keterangan"].astype(str).str.contains("NITKU", case=False, na=False)
        ]

        if filtered_df.empty:
            log.warning("No rows found with 'NITKU' in 'Keterangan'")
            return []

        log.info(f"Found {len(filtered_df)} ERROR rows to process")

        # 2. Read XML file
        # Check file size first? For now read all lines (efficient enough for < 100MB)
        log.info(f"Reading XML file: {xml_path}")
        if not os.path.exists(xml_path):
            log.error(f"XML file not found: {xml_path}")
            return []

        if os.path.getsize(xml_path) == 0:
            log.error("Selected XML file is empty (0 bytes)")
            return []

        xml_lines: List[str] = []
        xml_markers = ("<?xml", "<TaxInvoice", "<TaxInvoice>", "</TaxInvoice>")
        for encoding in ("utf-8-sig", "utf-16", "utf-16-le", "utf-16-be"):
            try:
                with open(xml_path, "r", encoding=encoding) as f:
                    xml_lines = f.readlines()

                if xml_lines and any(
                    marker in line for marker in xml_markers for line in xml_lines[:200]
                ):
                    break

                # Decoded but does not look like expected XML content.
                xml_lines = []
            except UnicodeError:
                continue

        if not xml_lines:
            log.error(
                "Unable to read XML content. File may be empty or encoded with unsupported format"
            )
            return []

        total_lines = len(xml_lines)

        # Pre-check: validate whether Excel line numbers are plausible for this XML file.
        # This helps detect mismatched Excel/XML pair early and avoids noisy per-row errors.
        numeric_line_no: List[int] = []
        for value in filtered_df["Line No"]:
            parsed_line_no = _parse_line_no(value)
            if parsed_line_no is not None:
                numeric_line_no.append(parsed_line_no)

        if not numeric_line_no:
            log.warning("No valid numeric 'Line No' found after filtering")
            return []

        oob_precheck_count = sum(
            1
            for line_value in numeric_line_no
            if line_value < 1 or line_value > total_lines
        )
        oob_precheck_ratio = oob_precheck_count / len(numeric_line_no)
        min_precheck_rows = 5
        oob_ratio_threshold = 0.8
        if (
            len(numeric_line_no) >= min_precheck_rows
            and oob_precheck_ratio >= oob_ratio_threshold
        ):
            log.warning(
                "Line number mismatch detected: "
                f"{oob_precheck_count}/{len(numeric_line_no)} rows are out of bounds "
                f"for XML with {total_lines} lines. "
                "Please ensure the selected Excel and XML files are matching pair "
                "(same source/version/format). Parser will continue and skip invalid rows."
            )

        # 3. Process each error
        out_of_bounds_count = 0
        invalid_line_no_count = 0
        oob_logged_examples = 0
        invalid_logged_examples = 0
        max_logged_examples = 5

        for row_idx in filtered_df.index:
            row_line_no = filtered_df.at[row_idx, "Line No"]
            row_keterangan = filtered_df.at[row_idx, "Keterangan"]
            try:
                parsed_line_no = _parse_line_no(row_line_no)
                if parsed_line_no is None:
                    raise ValueError("Invalid line number")

                line_no = parsed_line_no - 1  # Convert 1-based to 0-based index.

                # Validation: Check bounds
                if line_no < 0 or line_no >= total_lines:
                    out_of_bounds_count += 1
                    if oob_logged_examples < max_logged_examples:
                        log.warning(
                            f"Line number {line_no + 1} is out of bounds for XML file ({total_lines} lines)"
                        )
                        oob_logged_examples += 1
                    elif oob_logged_examples == max_logged_examples:
                        log.warning(
                            "More out-of-bounds line numbers found; further details are omitted"
                        )
                        oob_logged_examples += 1
                    continue

                # Get the target line
                target_line = xml_lines[line_no]

                # Verify it contains BuyerIDTKU (as mostly expected for this specific error)
                if "BuyerIDTKU" not in target_line:
                    # It might be nearby or the 'Line No' might not point exactly to the tag
                    # But per requirements, we assume it refers to this.
                    # We'll log a warning but try to proceed if possible or skip.
                    log.warning(
                        f"Line {line_no + 1} does not contain 'BuyerIDTKU': {target_line.strip()}"
                    )
                    # continue # Uncomment if we want strict enforcement

                # Parse logic: Find parent <TaxInvoice>
                # Go backwards from line_no
                start_idx = -1
                for i in range(line_no, -1, -1):
                    if "<TaxInvoice>" in xml_lines[i]:
                        start_idx = i
                        break

                if start_idx == -1:
                    log.error(
                        f"Could not find <TaxInvoice> parent for line {line_no + 1}"
                    )
                    continue

                # Search forwards for RefDesc and BuyerIDTKU values within this block
                # The block ends at next </TaxInvoice>
                buyer_id_tku = ""
                ref_desc = ""

                # We search from start_idx downwards until </TaxInvoice>
                for i in range(start_idx, total_lines):
                    line_content = xml_lines[i]

                    if "</TaxInvoice>" in line_content:
                        break

                    if "<BuyerIDTKU>" in line_content:
                        # Extract value: <BuyerIDTKU>VALUE</BuyerIDTKU>
                        try:
                            buyer_id_tku = line_content.split("<BuyerIDTKU>")[1].split(
                                "</BuyerIDTKU>"
                            )[0]
                        except IndexError:
                            pass

                    if "<RefDesc>" in line_content:
                        try:
                            ref_desc = line_content.split("<RefDesc>")[1].split(
                                "</RefDesc>"
                            )[0]
                        except IndexError:
                            pass

                results.append(
                    {
                        "Line No": row_line_no,
                        "BuyerIDTKU": buyer_id_tku,
                        "RefDesc": ref_desc,
                        "Keterangan": row_keterangan,
                    }
                )

            except (ValueError, TypeError):
                invalid_line_no_count += 1
                if invalid_logged_examples < max_logged_examples:
                    log.warning(f"Invalid Line No format: {row_line_no}")
                    invalid_logged_examples += 1
                elif invalid_logged_examples == max_logged_examples:
                    log.warning(
                        "More invalid 'Line No' formats found; further details are omitted"
                    )
                    invalid_logged_examples += 1
                continue

        if out_of_bounds_count > 0:
            log.warning(
                f"Skipped {out_of_bounds_count} rows due to out-of-bounds line numbers "
                f"for XML with {total_lines} lines"
            )

        if invalid_line_no_count > 0:
            log.warning(
                f"Skipped {invalid_line_no_count} rows due to invalid 'Line No' format"
            )

        return results

    except Exception as e:
        log.error(f"Error parsing XML errors: {str(e)}")
        raise
