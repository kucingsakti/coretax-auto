"""Action handler for Offline Bulk Rename PDF feature"""

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd

from src.models.enums import TaxType
from src.utils.logger import log


class OfflineBulkRenamePDFAction:
    """Action for offline bulk renaming of PDF files based on imported data"""

    def __init__(
        self,
        tax_type: TaxType,
        file_path: str,
        pdf_directory: str,
        progress_callback=None,
    ):
        """
        Initialize Offline Bulk Rename PDF action

        Args:
            tax_type: Type of tax (determines prefix)
            file_path: Path to the input file (.xlsx or .xml)
            pdf_directory: Directory containing PDF files to rename
            progress_callback: Callback function for progress updates
        """
        self.tax_type = tax_type
        self.file_path = file_path
        self.pdf_directory = Path(pdf_directory)
        self.progress_callback = progress_callback
        self.stop_requested = False

        # Data structure: {nomor_faktur: {referensi, tanggal, nama_lawan, ...}}
        self.lookup_data = {}

        # Results tracking
        self.results = []  # List of dicts for UI display
        self.renamed_count = 0
        self.not_found_count = 0
        self.error_count = 0

    def update_progress(self, message: str, percentage: int = 0):
        """Update progress via callback"""
        if self.progress_callback:
            self.progress_callback(message, percentage)
        log.info(f"Progress ({percentage}%): {message}")

    def is_stop_requested(self) -> bool:
        """Check if stop was requested"""
        return self.stop_requested

    def request_stop(self):
        """Request to stop the process"""
        self.stop_requested = True

    def execute(self) -> bool:
        """
        Execute the offline bulk rename process:
        1. Parse input file
        2. Build lookup dictionary by Nomor Faktur Pajak
        3. Scan PDF directory
        4. Extract nomor faktur from original filenames
        5. Match and rename
        """
        try:
            # 1. Parse File
            self.update_progress("Membaca file import...", 5)
            if not self._parse_file():
                return False

            if not self.lookup_data:
                self.update_progress("Tidak ada data valid dari file import.", 100)
                return False

            total_items = len(self.lookup_data)
            self.update_progress(
                f"File terload: {total_items} item. Memindai PDF...", 10
            )

            # 2. Scan PDF Directory
            if not self.pdf_directory.exists() or not self.pdf_directory.is_dir():
                self.update_progress(
                    f"Error: Direktori PDF tidak ditemukan: {self.pdf_directory}", 0
                )
                return False

            pdf_files = list(self.pdf_directory.glob("*.pdf"))
            if not pdf_files:
                self.update_progress("Tidak ada file PDF ditemukan di direktori.", 100)
                return False

            total_pdfs = len(pdf_files)
            self.update_progress(
                f"Ditemukan {total_pdfs} file PDF. Memulai proses rename...", 15
            )

            # 3. Process each PDF file
            for idx, pdf_file in enumerate(pdf_files):
                if self.is_stop_requested():
                    self.update_progress("Proses dihentikan oleh user.", 0)
                    return False

                progress = 15 + int((idx / total_pdfs) * 80)
                self.update_progress(
                    f"Memproses: {pdf_file.name} ({idx + 1}/{total_pdfs})", progress
                )

                self._process_single_pdf(pdf_file)

            # 4. Final Summary
            self.update_progress(
                f"Selesai. Renamed: {self.renamed_count}, Not Found: {self.not_found_count}, Errors: {self.error_count}",
                100,
            )
            return True

        except Exception as e:
            log.error(f"Error executing Offline Bulk Rename: {e}")
            self.update_progress(f"Error: {e}", 0)
            return False

    def _parse_file(self) -> bool:
        """Parse input file (.xlsx or .xml) and build lookup dictionary"""
        try:
            ext = Path(self.file_path).suffix.lower()

            if ext == ".xlsx":
                try:
                    # Try to read 'data' sheet with header at row 1 (index 0)
                    df = pd.read_excel(self.file_path, sheet_name="data", header=0)
                except ValueError:
                    log.warning("Sheet 'data' not found, defaulting to first sheet")
                    df = pd.read_excel(self.file_path, header=0)

                # Find required columns (flexible matching)
                ref_col = next(
                    (col for col in df.columns if "referensi" in str(col).lower()), None
                )
                faktur_col = next(
                    (
                        col
                        for col in df.columns
                        if "nomor faktur" in str(col).lower()
                        and "pajak" in str(col).lower()
                    ),
                    None,
                )
                tanggal_col = next(
                    (col for col in df.columns if "tanggal faktur" in str(col).lower()),
                    None,
                )

                # For nama_lawan, check based on tax type
                if (
                    self.tax_type == TaxType.PAJAK_KELUARAN
                    or self.tax_type == TaxType.RETUR_PAJAK_KELUARAN
                ):
                    nama_col = next(
                        (
                            col
                            for col in df.columns
                            if "nama" in str(col).lower()
                            and "pembeli" in str(col).lower()
                        ),
                        None,
                    )
                else:  # PAJAK_MASUKAN or RETUR_PAJAK_MASUKAN
                    nama_col = next(
                        (
                            col
                            for col in df.columns
                            if "nama" in str(col).lower()
                            and "penjual" in str(col).lower()
                        ),
                        None,
                    )

                if not ref_col or not faktur_col:
                    self.update_progress(
                        "Error: Kolom 'Referensi' atau 'Nomor Faktur Pajak' tidak ditemukan di Excel",
                        0,
                    )
                    return False

                # Build lookup dictionary
                for _, row in df.iterrows():
                    faktur_val = (
                        str(row[faktur_col]).strip()
                        if faktur_col and pd.notna(row[faktur_col])
                        else None
                    )
                    ref_val = (
                        str(row[ref_col]).strip()
                        if ref_col and pd.notna(row[ref_col])
                        else None
                    )
                    tanggal_val = (
                        str(row[tanggal_col]).strip()
                        if tanggal_col and pd.notna(row[tanggal_col])
                        else "unknown"
                    )
                    nama_val = (
                        str(row[nama_col]).strip()
                        if nama_col and pd.notna(row[nama_col])
                        else "unknown"
                    )

                    if (
                        faktur_val
                        and faktur_val.lower() != "nan"
                        and ref_val
                        and ref_val.lower() != "nan"
                    ):
                        # Remove dots from nomor faktur for matching (CoreTax format doesn't have dots)
                        faktur_clean = faktur_val.replace(".", "").replace("-", "")

                        self.lookup_data[faktur_clean] = {
                            "referensi": ref_val,
                            "tanggal": tanggal_val,
                            "nama_lawan": nama_val,
                            "nomor_faktur": faktur_val,
                            "original_row": row.to_dict(),
                        }

            elif ext == ".xml":
                tree = ET.parse(self.file_path)
                root = tree.getroot()

                # Parse XML structure - assuming standard CoreTax XML format
                # This is a simplified version, may need adjustment based on actual XML structure
                for faktur_elem in root.iter():
                    if "faktur" in faktur_elem.tag.lower():
                        ref_val = None
                        faktur_val = None
                        tanggal_val = "unknown"
                        nama_val = "unknown"

                        # Try to find child elements
                        for child in faktur_elem:
                            tag_lower = child.tag.lower()
                            if "refdesc" in tag_lower or "referensi" in tag_lower:
                                ref_val = child.text.strip() if child.text else None
                            elif (
                                "nomorfaktur" in tag_lower
                                or "nomorinvoice" in tag_lower
                            ):
                                faktur_val = child.text.strip() if child.text else None
                            elif "tanggal" in tag_lower:
                                tanggal_val = (
                                    child.text.strip() if child.text else "unknown"
                                )
                            elif "nama" in tag_lower:
                                nama_val = (
                                    child.text.strip() if child.text else "unknown"
                                )

                        if faktur_val and ref_val:
                            faktur_clean = faktur_val.replace(".", "").replace("-", "")
                            self.lookup_data[faktur_clean] = {
                                "referensi": ref_val,
                                "tanggal": tanggal_val,
                                "nama_lawan": nama_val,
                                "nomor_faktur": faktur_val,
                            }

            else:
                self.update_progress("Format file tidak didukung", 0)
                return False

            log.info(f"Parsed {len(self.lookup_data)} items from {self.file_path}")
            return True

        except Exception as e:
            log.error(f"Error parsing file: {e}")
            self.update_progress(f"Gagal baca file: {str(e)}", 0)
            return False

    def _process_single_pdf(self, pdf_file: Path):
        """Process a single PDF file: extract nomor faktur, match, and rename"""
        try:
            original_filename = pdf_file.name

            # Extract nomor faktur from original filename
            # Format: OutputTaxInvoice-e742f3f6-1ad4-4b34-9ee5-5a489ffb42db-0805935582605000-04002600009620392-0943019133647000.pdf
            # Split by '-' and get second from last
            parts = original_filename.replace(".pdf", "").split("-")

            if len(parts) < 2:
                log.warning(f"Filename format tidak sesuai: {original_filename}")
                self.error_count += 1
                self.results.append(
                    {
                        "original_filename": original_filename,
                        "status": "Error",
                        "message": "Format filename tidak sesuai",
                    }
                )
                return

            # Get second from last segment as nomor faktur
            nomor_faktur_from_file = parts[-2]

            # Try to match with lookup data
            if nomor_faktur_from_file in self.lookup_data:
                data = self.lookup_data[nomor_faktur_from_file]

                # Rename the file
                success = self._rename_file(
                    pdf_file,
                    data["referensi"],
                    data["tanggal"],
                    data["nama_lawan"],
                    data["nomor_faktur"],
                )

                if success:
                    self.renamed_count += 1
                    self.results.append(
                        {
                            "original_filename": original_filename,
                            "status": "Success",
                            "message": f"Renamed to: {self._generate_new_filename(data['referensi'], data['tanggal'], data['nama_lawan'], data['nomor_faktur'])}",
                        }
                    )
                else:
                    self.error_count += 1
                    self.results.append(
                        {
                            "original_filename": original_filename,
                            "status": "Error",
                            "message": "Gagal rename file",
                        }
                    )
            else:
                # Try alternative matching - remove leading zeros, try different formats
                found = False
                for key in self.lookup_data.keys():
                    # Match without leading zeros or try substring match
                    if (
                        key.lstrip("0") == nomor_faktur_from_file.lstrip("0")
                        or key in nomor_faktur_from_file
                        or nomor_faktur_from_file in key
                    ):
                        data = self.lookup_data[key]
                        success = self._rename_file(
                            pdf_file,
                            data["referensi"],
                            data["tanggal"],
                            data["nama_lawan"],
                            data["nomor_faktur"],
                        )
                        if success:
                            self.renamed_count += 1
                            self.results.append(
                                {
                                    "original_filename": original_filename,
                                    "status": "Success",
                                    "message": f"Renamed to: {self._generate_new_filename(data['referensi'], data['tanggal'], data['nama_lawan'], data['nomor_faktur'])}",
                                }
                            )
                            found = True
                            break
                        else:
                            self.error_count += 1
                            self.results.append(
                                {
                                    "original_filename": original_filename,
                                    "status": "Error",
                                    "message": "Gagal rename file",
                                }
                            )
                            found = True
                            break

                if not found:
                    self.not_found_count += 1
                    self.results.append(
                        {
                            "original_filename": original_filename,
                            "status": "Not Found",
                            "message": f"Nomor faktur {nomor_faktur_from_file} tidak ditemukan di data import",
                        }
                    )

        except Exception as e:
            log.error(f"Error processing {pdf_file.name}: {e}")
            self.error_count += 1
            self.results.append(
                {
                    "original_filename": pdf_file.name,
                    "status": "Error",
                    "message": str(e),
                }
            )

    def _generate_new_filename(
        self,
        referensi: str,
        tanggal: str,
        nama_lawan_transaksi: str,
        nomor_faktur_pajak: str,
    ) -> str:
        """Generate new filename (without actually renaming)"""
        # Determine prefix based on TaxType
        if self.tax_type == TaxType.PAJAK_KELUARAN:
            prefix = "pk"
        elif self.tax_type == TaxType.PAJAK_MASUKAN:
            prefix = "pm"
        elif self.tax_type == TaxType.RETUR_PAJAK_KELUARAN:
            prefix = "rpk"
        elif self.tax_type == TaxType.RETUR_PAJAK_MASUKAN:
            prefix = "rpm"
        else:
            prefix = "pk"  # Default

        # Clean up inputs - remove column prefixes
        referensi = self._remove_column_prefix(referensi, r"(?:referensi[\s_]*)(.*)")
        tanggal = self._remove_column_prefix(
            tanggal, r"(?:tanggal[\s_]*faktur(?:[\s_]*pajak)?[\s_]*)(.*)"
        )
        nama_lawan_transaksi = self._remove_column_prefix(
            nama_lawan_transaksi, r"(?:nama[\s_]*(?:pembeli|penjual)[\s_]*)(.*)"
        )
        nomor_faktur_pajak = self._remove_column_prefix(
            nomor_faktur_pajak, r"(?:no(?:mor)?[\s_]*faktur(?:[\s_]*pajak)?[\s_]*)(.*)"
        )

        # Sanitize components
        referensi = self._sanitize_filename(referensi)
        tanggal = self._sanitize_filename(tanggal)
        nama = (
            self._sanitize_filename(nama_lawan_transaksi)
            if nama_lawan_transaksi
            else "unknown"
        )
        nofp = (
            self._sanitize_filename(nomor_faktur_pajak)
            if nomor_faktur_pajak
            else "unknown"
        )

        # Construct new filename
        return f"{prefix}-{referensi}-{tanggal}-{nama}-{nofp}.pdf"

    def _rename_file(
        self,
        file_path: Path,
        referensi: str,
        tanggal: str,
        nama_lawan_transaksi: str = None,
        nomor_faktur_pajak: str = None,
    ) -> bool:
        """Rename file with standard convention: pk-{referensi}-{tanggal}-{nama}-{nomor_faktur}.pdf"""
        try:
            new_filename = self._generate_new_filename(
                referensi, tanggal, nama_lawan_transaksi, nomor_faktur_pajak
            )
            new_filepath = file_path.parent / new_filename

            # Handle duplicates
            counter = 1
            while new_filepath.exists():
                base_name = new_filename.replace(".pdf", "")
                new_filename = f"{base_name}_{counter}.pdf"
                new_filepath = file_path.parent / new_filename
                counter += 1

            file_path.rename(new_filepath)
            log.info(f"Renamed {file_path.name} to {new_filename}")
            return True
        except Exception as e:
            log.error(f"Error renaming file {file_path.name}: {e}")
            return False

    def _remove_column_prefix(self, text: str, pattern: str) -> str:
        """Remove column prefix from text using regex pattern"""
        if not text:
            return text
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return match.group(1)
        return text

    def _sanitize_filename(self, text: str) -> str:
        """Sanitize text for use in filename"""
        if not text:
            return "unknown"
        # Remove invalid filename characters
        sanitized = re.sub(r'[<>:"/\\|?*]', "_", text)
        # Remove extra whitespace
        sanitized = re.sub(r"\s+", " ", sanitized).strip()
        return sanitized if sanitized else "unknown"
