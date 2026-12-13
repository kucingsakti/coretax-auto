from datetime import date
from unittest.mock import MagicMock, PropertyMock

import src.actions.get_data as get_data_mod
from src.actions.invoice_filters import InvoiceFilterError

from src.actions.get_data import GetDataAction
from src.core.browser_controller import BrowserController
from src.models.enums import TaxType


def html_action(pages, filters_ok=True, bulan="Januari", tahun="2025"):
    a = GetDataAction(
        TaxType.PAJAK_KELUARAN, MagicMock(), masa_pajak_bulan=bulan, masa_pajak_tahun=tahun
    )
    a.wait_for_element = MagicMock(return_value=True)
    a.extract_table_data = MagicMock(side_effect=[list(p) for p in pages])
    a._apply_filters = MagicMock(return_value=filters_ok)
    a._click_next_page = MagicMock(side_effect=[True] * (len(pages) - 1) + [False])
    a.data_handler.save_json = MagicMock(return_value="/fake.json")
    a.data_handler.save_xlsx = MagicMock(return_value="/fake.xlsx")
    return a


def test_progress_is_clamped():
    a = GetDataAction(TaxType.PAJAK_KELUARAN, MagicMock())
    seen = []
    a.set_progress_callback(lambda m, p: seen.append(p))
    a.update_progress("x", 150)
    a.update_progress("y", -5)
    assert seen == [100, 0]


def test_html_path_paginates_and_dedupes():
    a = html_action(pages=[[{"A": "1"}, {"A": "2"}], [{"A": "2"}, {"A": "3"}]])
    assert a.execute_with_html_extraction() is True
    assert a.data_handler.save_json.call_args.args[0] == [{"A": "1"}, {"A": "2"}, {"A": "3"}]
    assert a.data_handler.save_json.call_args.args[1] == a._generate_filename()
    a._apply_filters.assert_called_once()



def test_html_path_applies_filters_even_when_all_semua():
    a = html_action(pages=[[{"A": "1"}]], bulan=None, tahun=None)
    assert a.execute_with_html_extraction() is True
    a._apply_filters.assert_called_once()


def test_filename_uses_filter_suffix():
    a = GetDataAction(
        TaxType.PAJAK_KELUARAN,
        MagicMock(),
        tanggal_faktur_dari=date(2026, 12, 10),
        tanggal_faktur_sampai=date(2026, 12, 11),
    )
    assert a._generate_filename().startswith("pajak_keluaran_20261210-20261211_")
    b = GetDataAction(
        TaxType.PAJAK_MASUKAN, MagicMock(), masa_pajak_bulan="Desember", masa_pajak_tahun="2026"
    )
    assert b._generate_filename().startswith("pajak_masukan_202612_")


def test_apply_filters_reports_error(monkeypatch):
    def fail(driver, filters):
        raise InvoiceFilterError("Filter tidak sesuai di CoreTax: x")

    monkeypatch.setattr(get_data_mod, "apply_invoice_filters", fail)
    a = GetDataAction(TaxType.PAJAK_KELUARAN, MagicMock())
    messages = []
    a.set_progress_callback(lambda m, p=0: messages.append(m))
    assert a._apply_filters() is False
    assert messages[-1] == "ERROR: Gagal menerapkan filter: Filter tidak sesuai di CoreTax: x"

def test_html_path_fails_when_filter_fails():
    a = html_action(pages=[[{"A": "1"}]], filters_ok=False)
    assert a.execute_with_html_extraction() is False
    a.data_handler.save_json.assert_not_called()


def test_html_path_stop_does_not_save():
    a = html_action(pages=[[{"A": "1"}], [{"A": "2"}]])
    a.stop_requested = True
    assert a.execute_with_html_extraction() is False
    a.data_handler.save_json.assert_not_called()


def test_html_path_saves_xlsx_when_requested():
    a = html_action(pages=[[{"A": "1"}]])
    a.output_format = "xlsx"
    assert a.execute_with_html_extraction() is True
    assert a.data_handler.save_xlsx.call_args.args[1] == a._generate_filename()


def test_clear_network_responses_clears_history():
    bc = BrowserController()
    bc.driver = MagicMock()
    bc.clear_request_history = MagicMock()
    bc.clear_network_responses()
    bc.clear_request_history.assert_called_once()


def test_extract_table_data_names_empty_headers():
    a = GetDataAction(TaxType.PAJAK_KELUARAN, MagicMock())
    a.driver.execute_script.side_effect = [["No", "", "Nama"], []]
    a.extract_table_data("table")
    assert a.driver.execute_script.call_args_list[1].args[1] == ["No", "Column_2", "Nama"]
