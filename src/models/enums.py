"""Enumerations for CoreTax Auto"""

from enum import Enum


class TaxType(Enum):
    """Types of tax"""
    PAJAK_KELUARAN = "Pajak Keluaran"
    PAJAK_MASUKAN = "Pajak Masukan"
    RETUR_PAJAK_KELUARAN = "Retur Pajak Keluaran"
    RETUR_PAJAK_MASUKAN = "Retur Pajak Masukan"


class ActionType(Enum):
    """Types of actions that can be performed"""
    DOWNLOAD_PDF = "Download PDF"
    DOWNLOAD_XML_MONITORING = "Download XML Monitoring"
    GET_DATA_JSON = "Get Data (JSON)"
    GET_DATA_XLSX = "Get Data (XLSX)"
    GET_DETAIL_DATA_JSON = "Get Detail Data (JSON)"
    GET_DETAIL_DATA_XLSX = "Get Detail Data (XLSX)"
    DOWNLOAD_XLSX = "Download XLSX (Excel Export)"
    CEK_NIK_NPWP = "Cek NIK NPWP"
    CEK_IMPORT_CORETAX = "Cek Import CoreTax"
    UPLOAD_FAKTUR_PREVIEW = "Pratinjau Upload Faktur"
    UPLOAD_FAKTUR = "Upload Faktur"


class AppState(Enum):
    """Application states"""
    IDLE = "idle"
    FETCHING_PROXY = "fetching_proxy"
    BROWSER_LAUNCHING = "browser_launching"
    BROWSER_READY = "browser_ready"
    PROCESSING = "processing"
    COMPLETED = "completed"
    ERROR = "error"
