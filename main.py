"""
CoreTax Auto - Main Entry Point
Automation tool for extracting data from CoreTax
"""

import sys
import multiprocessing
from pathlib import Path

# CRITICAL: freeze_support() must be called at the very beginning for PyInstaller
# This prevents the exe from spawning new windows when using subprocess/multiprocessing
if __name__ == "__main__":
    multiprocessing.freeze_support()

# Add src to path
sys.path.insert(0, str(Path(__file__).parent))

from src.gui.app import run_app
from src.utils.logger import log
from src.core.config import config


def main():
    """Main entry point"""
    try:
        log.info("=" * 60)
        log.info("CoreTax Auto - Starting Application")
        log.info("=" * 60)

        # Display configuration
        log.info(f"Appearance: {config.get('app.appearance')}")
        log.info(f"Theme: {config.get('app.theme')}")
        log.info(f"Proxy URL: {config.get('proxy.url')}")

        # Run GUI
        run_app()

    except KeyboardInterrupt:
        log.info("Application interrupted by user")
        sys.exit(0)

    except Exception as e:
        log.error(f"Fatal error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
