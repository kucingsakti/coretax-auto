from unittest.mock import MagicMock, PropertyMock

from src.actions.get_data import GetDataAction
from src.core.browser_controller import BrowserController
from src.models.enums import TaxType


def html_action(pages, filters_ok=True, bulan="Januari", tahun="2025"):
    a = GetDataAction(
        TaxType.PAJAK_KELUARAN, MagicMock(), masa_pajak_bulan=bulan, masa_pajak_tahun=tahun
    )
    a.wait_for_element = MagicMock(return_value=True)
    a.extract_table_data = MagicMock(side_effect=[list(p) for p in pages])
    a._select_tahun_pajak = MagicMock(return_value=filters_ok)
    a._select_masa_pajak = MagicMock(return_value=filters_ok)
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
    a._select_tahun_pajak.assert_called_once()
    a._select_masa_pajak.assert_called_once()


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
