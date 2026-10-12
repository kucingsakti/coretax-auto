"""Proxy management module"""

import requests
import random
import urllib3
from typing import List, Optional
from src.utils.logger import log
from src.core.config import config

# Disable SSL warnings for proxy testing
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


class ProxyManager:
    """Manages proxy fetching and validation"""

    def __init__(self):
        """Initialize proxy manager"""
        self.proxies: List[str] = []
        self.current_proxy: Optional[str] = None
        self.manual_proxy = config.get('proxy.manual', '')
        self.proxy_url = config.get('proxy.url')
        self.timeout = config.get('proxy.timeout', 5)
        self.max_attempts = config.get('proxy.max_attempts', 10)

    def fetch_proxies(self) -> bool:
        """
        Fetch proxies from the configured URL

        Returns:
            bool: True if proxies were fetched successfully
        """
        try:
            log.info(f"Fetching proxies from {self.proxy_url}")
            response = requests.get(self.proxy_url, timeout=10)
            response.raise_for_status()

            # Parse proxy list
            proxy_list = response.text.strip().split('\n')
            self.proxies = [p.strip() for p in proxy_list if p.strip() and ':' in p]

            log.info(f"Fetched {len(self.proxies)} proxies")
            return len(self.proxies) > 0

        except Exception as e:
            log.error(f"Error fetching proxies: {e}")
            return False

    def get_random_proxy(self) -> Optional[str]:
        """
        Get a random proxy from the list

        Returns:
            Optional[str]: Proxy URL or None if no proxies available
        """
        if not self.proxies:
            log.warning("No proxies available, fetching...")
            if not self.fetch_proxies():
                return None

        self.current_proxy = random.choice(self.proxies)
        log.info(f"Selected proxy: {self.current_proxy}")
        return self.current_proxy

    def test_proxy(self, proxy: str) -> bool:
        """
        Test if a proxy is working with both HTTP and HTTPS

        Args:
            proxy: Proxy URL to test

        Returns:
            bool: True if proxy is working
        """
        try:
            proxies = {
                'http': f'http://{proxy}',
                'https': f'http://{proxy}'
            }

            # Test HTTP first (faster)
            response = requests.get(
                'http://www.google.com',
                proxies=proxies,
                timeout=self.timeout
            )
            if response.status_code != 200:
                return False

            # Test HTTPS (important for CoreTax)
            response = requests.get(
                'https://www.google.com',
                proxies=proxies,
                timeout=self.timeout,
                verify=False  # Skip SSL verification for proxy test
            )
            return response.status_code == 200

        except Exception as e:
            log.debug(f"Proxy {proxy} failed test: {e}")
            return False

    def get_working_proxy(self, max_attempts: Optional[int] = None) -> Optional[str]:
        """
        Get a working proxy by testing proxies
        Uses manual proxy if configured, otherwise tests random proxies from list

        Args:
            max_attempts: Maximum number of proxies to test (uses config value if not provided)

        Returns:
            Optional[str]: Working proxy URL or None
        """
        if max_attempts is None:
            max_attempts = self.max_attempts

        # If manual proxy is configured, test it first
        if self.manual_proxy:
            log.info(f"Testing manual proxy: {self.manual_proxy}")
            if self.test_proxy(self.manual_proxy):
                log.info(f"Manual proxy is working: {self.manual_proxy}")
                self.current_proxy = self.manual_proxy
                return self.manual_proxy
            else:
                log.warning(f"Manual proxy failed test: {self.manual_proxy}")
                return None

        # Otherwise, fetch and test proxies from list
        if not self.proxies:
            if not self.fetch_proxies():
                return None

        log.info(f"Testing proxies (max {max_attempts} attempts)...")
        for attempt in range(max_attempts):
            proxy = self.get_random_proxy()
            if proxy and self.test_proxy(proxy):
                log.info(f"Found working proxy: {proxy}")
                return proxy
            log.debug(f"Attempt {attempt + 1}/{max_attempts} failed")

        log.warning(f"No working proxy found after {max_attempts} attempts")
        return None

    def format_proxy_for_playwright(self, proxy: Optional[str] = None) -> Optional[dict]:
        """
        Format proxy for Playwright browser

        Args:
            proxy: Proxy URL (uses current_proxy if not specified)

        Returns:
            Optional[dict]: Formatted proxy dict for Playwright
        """
        proxy_str = proxy or self.current_proxy
        if not proxy_str:
            return None

        # Parse proxy string (format: ip:port or ip:port:username:password)
        parts = proxy_str.split(':')

        if len(parts) >= 2:
            proxy_dict = {
                'server': f'http://{parts[0]}:{parts[1]}'
            }

            # Add auth if provided
            if len(parts) >= 4:
                proxy_dict['username'] = parts[2]
                proxy_dict['password'] = parts[3]

            return proxy_dict

        return None

    def format_proxy_for_selenium_wire(self, proxy: Optional[str] = None) -> Optional[dict]:
        """
        Format proxy for Selenium Wire

        Args:
            proxy: Proxy URL (uses current_proxy if not specified)

        Returns:
            Optional[dict]: Formatted proxy dict for Selenium Wire
        """
        proxy_str = proxy or self.current_proxy
        if not proxy_str:
            return None

        # Parse proxy string (format: ip:port or ip:port:username:password)
        parts = proxy_str.split(':')

        if len(parts) >= 2:
            # Basic proxy format
            if len(parts) >= 4:
                # With authentication
                proxy_url = f'http://{parts[2]}:{parts[3]}@{parts[0]}:{parts[1]}'
            else:
                # Without authentication
                proxy_url = f'http://{parts[0]}:{parts[1]}'

            return {
                'http': proxy_url,
                'https': proxy_url,
                'no_proxy': 'localhost,127.0.0.1'
            }

        return None
