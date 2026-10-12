"""
Pytest configuration and fixtures for CoreTax Auto test suite.
"""
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest


# Add repo root to sys.path for imports
REPO_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(REPO_ROOT))


@pytest.fixture
def fake_driver():
    """
    Provides a mocked Selenium WebDriver for testing.

    Returns:
        MagicMock: A mock WebDriver instance
    """
    return MagicMock()
