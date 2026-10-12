"""Logging utility using loguru"""

import sys
import os
import logging
from pathlib import Path

# Try to import loguru, fallback to standard logging if not available
try:
    from loguru import logger
    LOGURU_AVAILABLE = True
except ImportError:
    LOGURU_AVAILABLE = False
    logger = None


class LoggerSetup:
    """Setup and configure logging"""

    @staticmethod
    def get_executable_dir():
        """Get directory where executable is located"""
        if getattr(sys, 'frozen', False):
            # Running as executable
            return Path(sys.executable).parent
        else:
            # Running as script
            return Path(__file__).parent.parent.parent

    @staticmethod
    def setup_standard_logging(log_dir: str = "logs", level: str = "INFO"):
        """Setup standard Python logging as fallback"""
        try:
            base_dir = LoggerSetup.get_executable_dir()
            log_path = base_dir / log_dir
            log_path.mkdir(exist_ok=True)
            
            # Create logger
            logger = logging.getLogger('coretax_auto')
            logger.setLevel(getattr(logging, level.upper(), logging.INFO))
            
            # Clear existing handlers
            logger.handlers.clear()
            
            # Console handler
            if sys.stdout is not None:
                console_handler = logging.StreamHandler(sys.stdout)
                console_handler.setLevel(getattr(logging, level.upper(), logging.INFO))
                console_formatter = logging.Formatter(
                    '%(asctime)s | %(levelname)-8s | %(name)s:%(funcName)s - %(message)s'
                )
                console_handler.setFormatter(console_formatter)
                logger.addHandler(console_handler)
            
            # File handler
            try:
                file_handler = logging.FileHandler(log_path / "coretax_auto.log")
                file_handler.setLevel(logging.DEBUG)
                file_formatter = logging.Formatter(
                    '%(asctime)s | %(levelname)-8s | %(name)s:%(funcName)s:%(lineno)d - %(message)s'
                )
                file_handler.setFormatter(file_formatter)
                logger.addHandler(file_handler)
            except Exception:
                pass  # Continue without file logging
            
            logger.info("Standard logger initialized")
            return logger
            
        except Exception as e:
            # Ultimate fallback
            logger = logging.getLogger('coretax_auto')
            logger.setLevel(logging.INFO)
            return logger

    @staticmethod
    def setup(log_dir: str = "logs", level: str = "INFO"):
        """
        Setup logger with file and console output

        Args:
            log_dir: Directory to store log files
            level: Logging level (DEBUG, INFO, WARNING, ERROR)
        """
        # If loguru is not available or fails, use standard logging
        if not LOGURU_AVAILABLE:
            return LoggerSetup.setup_standard_logging(log_dir, level)
        
        try:
            # Get base directory (executable dir or project root)
            base_dir = LoggerSetup.get_executable_dir()
            log_path = base_dir / log_dir
            
            # Create logs directory
            log_path.mkdir(exist_ok=True)

            # Remove default handler
            logger.remove()

            # Add console handler only if stdout is available (not None)
            if sys.stdout is not None:
                try:
                    logger.add(
                        sys.stdout,
                        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan> - <level>{message}</level>",
                        level=level,
                        colorize=True
                    )
                except Exception as e:
                    # If stdout fails, continue without console logging
                    pass

            # Add file handler for all logs (with error handling)
            try:
                logger.add(
                    str(log_path / "coretax_auto_{time:YYYY-MM-DD}.log"),
                    format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
                    level="DEBUG",
                    rotation="500 MB",
                    retention="10 days",
                    compression="zip"
                )
            except Exception as e:
                # If file logging fails, continue without it
                pass

            # Add file handler for errors only (with error handling)
            try:
                logger.add(
                    str(log_path / "errors_{time:YYYY-MM-DD}.log"),
                    format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
                    level="ERROR",
                    rotation="100 MB",
                    retention="30 days"
                )
            except Exception as e:
                # If error file logging fails, continue without it
                pass

            logger.info("Logger initialized")
            return logger

        except Exception as e:
            # Fallback to standard logging
            return LoggerSetup.setup_standard_logging(log_dir, level)


# Initialize logger
try:
    log = LoggerSetup.setup()
except Exception as e:
    # Ultimate fallback
    log = LoggerSetup.setup_standard_logging()
