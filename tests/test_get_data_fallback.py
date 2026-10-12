"""
Tests for GetDataAction HTML fallback when network capture is unavailable.
"""
from unittest.mock import MagicMock

from src.actions.get_data import GetDataAction
from src.models.enums import TaxType


def test_html_fallback_when_network_capture_unavailable():
    """
    Test that GetDataAction falls back to HTML extraction when network
    tracking is not available on the browser controller.

    Reproduces the issue where recursive calls would cause stack overflow.
    After the fix, execute() should cleanly delegate to execute_with_html_extraction()
    when network tracking is unavailable.
    """
    # Setup mock browser controller with network tracking disabled
    bc = MagicMock()
    bc.is_network_tracking_available.return_value = False

    # Setup mock driver
    driver = MagicMock()

    # Create action with browser controller
    action = GetDataAction(
        TaxType.PAJAK_KELUARAN,
        driver,
        output_format="json",
        browser_controller=bc
    )

    # Stub wait_for_element to return True (table found)
    action.wait_for_element = MagicMock(return_value=True)

    # Stub extract_table_data to return sample data
    action.extract_table_data = MagicMock(return_value=[{"col": "val"}])

    # Stub filters and pagination (single page)
    action._select_tahun_pajak = MagicMock(return_value=True)
    action._select_masa_pajak = MagicMock(return_value=True)
    action._click_next_page = MagicMock(return_value=False)

    # Stub data_handler.save_json to return a filepath
    action.data_handler.save_json = MagicMock(return_value="/fake/path.json")

    # Execute the action
    result = action.execute()

    # Verify behavior
    assert result is True, "Action should complete successfully"
    assert bc.is_network_tracking_available.call_count == 1, \
        "is_network_tracking_available should be called exactly once"

    # Verify HTML extraction was attempted
    action.wait_for_element.assert_called()
    action.extract_table_data.assert_called()
    action.data_handler.save_json.assert_called_once()
