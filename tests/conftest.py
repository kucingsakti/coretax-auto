"""
Pytest configuration and fixtures for CoreTax Auto test suite.
"""
import faulthandler
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest


# Add repo root to sys.path for imports
REPO_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(REPO_ROOT))

# Hard per-test limit: a test that hangs gets its traceback printed and the run
# is killed, instead of spinning (and growing memory) until the machine dies.
TEST_TIMEOUT_SECONDS = float(os.environ.get("CORETAX_TEST_TIMEOUT", "60"))


@pytest.fixture(autouse=True)
def _hard_test_timeout():
    faulthandler.dump_traceback_later(TEST_TIMEOUT_SECONDS, exit=True)
    yield
    faulthandler.cancel_dump_traceback_later()


@pytest.fixture
def fake_driver():
    """
    Provides a mocked Selenium WebDriver for testing.

    Returns:
        MagicMock: A mock WebDriver instance
    """
    return MagicMock()
