"""Tests for BrowserController impersonating the representative account after login.

CoreTax home page (home-portal/id-ID/), checked 2026-12: the profile button in the
top-right corner (.tw-profile-wrap button.tw-profilebtn-wide) shows the active
account's .tw-profile-npwp / .tw-profile-name. It opens .tw-profile-menu, which
lists button.tw-pm-imp-item entries: first the login account ("Akun Utama"), then
the companies it represents ("Akun Perwakilan"). Clicking an item reloads the
portal as that account.
"""
from unittest.mock import MagicMock

import pytest
from selenium.common.exceptions import WebDriverException

import src.core.browser_controller as bc_module
from src.core.browser_controller import BrowserController

PERSON = {"name": "BACHRUDDIN", "npwp": "3514121812740001"}
COMPANY = {"name": "UNICHELL MAKMUR INDONESIA", "npwp": "0935152777619000"}


class FakePortal:
    """A CoreTax session: the login page for `login_polls` state checks, then home."""

    def __init__(self, items=(PERSON, COMPANY), active=PERSON, login_polls=0,
                 switch_works=True, errors_after_click=0):
        self.items = list(items)
        self.active = active
        self.login_polls = login_polls
        self.switch_works = switch_works
        self.errors_after_click = errors_after_click
        self.profile_button = MagicMock(name="profile_button")
        self.item_elements = [MagicMock(name=f"item{i}") for i in range(len(self.items))]
        self.clicked_items = []

    def state(self):
        if self.login_polls > 0:
            self.login_polls -= 1
            return None
        return {"npwp": self.active["npwp"], "name": self.active["name"], "items": self.items}

    def run_script(self, script, *args):
        if script == BrowserController.IMPERSONATE_STATE_SCRIPT:
            if self.errors_after_click and self.clicked_items:
                self.errors_after_click -= 1
                raise WebDriverException("page is navigating")
            return self.state()
        if script == BrowserController.CLICK_SCRIPT:
            index = self.item_elements.index(args[0])
            self.clicked_items.append(index)
            if self.switch_works:
                self.active = self.items[index]
            return None
        raise AssertionError(f"unexpected script: {script[:60]}")

    def driver(self):
        driver = MagicMock()
        driver.execute_script.side_effect = self.run_script

        def find_element(by, selector):
            assert selector == BrowserController.PROFILE_BUTTON_SELECTOR
            return self.profile_button

        def find_elements(by, selector):
            assert selector == BrowserController.IMPERSONATE_ITEM_SELECTOR
            return self.item_elements

        driver.find_element.side_effect = find_element
        driver.find_elements.side_effect = find_elements
        return driver


@pytest.fixture
def controller(monkeypatch):
    monkeypatch.setattr(bc_module.time, "sleep", lambda s: None)
    bc = BrowserController()
    bc.is_running = True
    bc.MAIN_PAGE_TIMEOUT = 0.05
    bc.IMPERSONATE_LIST_TIMEOUT = 0.05
    bc.IMPERSONATE_SWITCH_TIMEOUT = 0.05
    bc.LOGIN_POLL_INTERVAL = 0.0
    return bc


def test_switches_to_second_account_in_impersonate_list(controller):
    portal = FakePortal()
    controller.driver = portal.driver()

    assert controller._impersonate_company() is True

    portal.profile_button.click.assert_called_once()
    assert portal.clicked_items == [1]
    assert portal.active == COMPANY


def test_waits_for_home_page_before_switching(controller):
    controller.MAIN_PAGE_TIMEOUT = 5
    portal = FakePortal(login_polls=3)
    controller.driver = portal.driver()

    assert controller._impersonate_company() is True

    assert portal.clicked_items == [1]


def test_gives_up_when_home_page_never_opens(controller):
    portal = FakePortal(login_polls=10**9)
    controller.driver = portal.driver()

    assert controller._impersonate_company() is False

    portal.profile_button.click.assert_not_called()
    assert portal.clicked_items == []


def test_stops_waiting_when_browser_is_closed(controller):
    controller.MAIN_PAGE_TIMEOUT = 3600
    portal = FakePortal(login_polls=10**9)
    controller.driver = portal.driver()
    polls = {"n": 0}
    original = portal.run_script

    def run_script(script, *args):
        polls["n"] += 1
        if polls["n"] == 3:
            controller.is_running = False
        return original(script, *args)

    controller.driver.execute_script.side_effect = run_script

    assert controller._impersonate_company() is False
    assert polls["n"] == 3


def test_does_nothing_without_representative_account(controller):
    portal = FakePortal(items=[PERSON])
    controller.driver = portal.driver()

    assert controller._impersonate_company() is False

    portal.profile_button.click.assert_not_called()
    assert portal.clicked_items == []


def test_does_nothing_when_already_impersonating(controller):
    portal = FakePortal(active=COMPANY)
    controller.driver = portal.driver()

    assert controller._impersonate_company() is True

    portal.profile_button.click.assert_not_called()
    assert portal.clicked_items == []


def test_reports_failure_when_header_does_not_change(controller):
    portal = FakePortal(switch_works=False)
    controller.driver = portal.driver()

    assert controller._impersonate_company() is False

    assert portal.clicked_items == [1]


def test_tolerates_script_errors_while_portal_reloads(controller):
    controller.IMPERSONATE_SWITCH_TIMEOUT = 5
    portal = FakePortal(errors_after_click=2)
    controller.driver = portal.driver()

    assert controller._impersonate_company() is True


# --- auto_login hands over to impersonation ----------------------------------


class FakeConfig:
    def __init__(self, auto_impersonate):
        self.values = {
            "urls.CORETAX_URL": "https://coretaxdjp.pajak.go.id/",
            "urls.CORETAX_URL_LOGIN": "https://coretaxdjp.pajak.go.id/identityproviderportal/Account/Login",
            "coretax.selected_account": "Default",
            "coretax.accounts": [{"name": "Default", "username": "123", "password": "secret"}],
            "coretax.auto_submit_login": True,
        }
        if auto_impersonate is not None:
            self.values["coretax.auto_impersonate"] = auto_impersonate

    def get(self, key, default=None):
        return self.values.get(key, default)


def login_controller(controller, monkeypatch, auto_impersonate, fill_ok=True):
    monkeypatch.setattr(bc_module, "config", FakeConfig(auto_impersonate))
    controller.driver = MagicMock()
    controller.driver.current_url = FakeConfig(None).values["urls.CORETAX_URL_LOGIN"]
    monkeypatch.setattr(controller, "navigate", lambda url: True)
    monkeypatch.setattr(controller, "_ensure_verification_shown", lambda url: True)
    monkeypatch.setattr(controller, "_fill_login_form", lambda *a, **kw: fill_ok)
    impersonate = MagicMock(return_value=True)
    monkeypatch.setattr(controller, "_impersonate_company", impersonate)
    return impersonate


@pytest.mark.parametrize("auto_impersonate", [True, None])
def test_auto_login_impersonates_by_default(controller, monkeypatch, auto_impersonate):
    impersonate = login_controller(controller, monkeypatch, auto_impersonate)

    assert controller.auto_login() is True

    impersonate.assert_called_once()


def test_auto_login_skips_impersonation_when_disabled(controller, monkeypatch):
    impersonate = login_controller(controller, monkeypatch, False)

    assert controller.auto_login() is True

    impersonate.assert_not_called()


def test_auto_login_skips_impersonation_when_login_form_fails(controller, monkeypatch):
    impersonate = login_controller(controller, monkeypatch, True, fill_ok=False)

    assert controller.auto_login() is False

    impersonate.assert_not_called()


def test_failed_impersonation_does_not_fail_login(controller, monkeypatch):
    impersonate = login_controller(controller, monkeypatch, True)
    impersonate.return_value = False

    assert controller.auto_login() is True
