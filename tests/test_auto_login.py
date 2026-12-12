"""Tests for BrowserController.auto_login against the CoreTax login page.

The login page (identityproviderportal/Account/Login) renders:
  input#userid[name=Username], input#password[name=Password],
  an ALTCHA widget that writes its proof-of-work token into input[name=altcha],
  and button#loginButton.
"""
from unittest.mock import MagicMock

import pytest

import src.core.browser_controller as bc_module
from src.core.browser_controller import BrowserController

LOGIN_URL = "https://coretaxdjp.pajak.go.id/identityproviderportal/Account/Login"


class FakeConfig:
    def __init__(self, auto_submit=False, username="1234567890123456", password="secret"):
        self.values = {
            "urls.CORETAX_URL": "https://coretaxdjp.pajak.go.id/",
            "urls.CORETAX_URL_LOGIN": LOGIN_URL,
            "coretax.selected_account": "Default",
            "coretax.accounts": [{"name": "Default", "username": username, "password": password}],
            "coretax.auto_submit_login": auto_submit,
        }

    def get(self, key, default=None):
        return self.values.get(key, default)


def make_driver(present, altcha_states, current_url=LOGIN_URL + "?ReturnUrl=%2F"):
    """present: CSS selector -> element mock. altcha_states: successive ALTCHA states."""
    driver = MagicMock()
    driver.current_url = current_url
    driver.find_elements.side_effect = lambda by, sel: [present[sel]] if sel in present else []
    states = iter(altcha_states)
    last = {"v": altcha_states[-1]}

    def run_script(script, *args):
        try:
            last["v"] = next(states)
        except StopIteration:
            pass
        return last["v"]

    driver.execute_script.side_effect = run_script
    return driver


@pytest.fixture
def controller(monkeypatch):
    monkeypatch.setattr(bc_module.time, "sleep", lambda s: None)
    bc = BrowserController()
    bc.LOGIN_FIELD_TIMEOUT = 0.05
    bc.ALTCHA_TIMEOUT = 0.05
    bc.LOGIN_POLL_INTERVAL = 0.0
    return bc


def use_config(monkeypatch, **kw):
    monkeypatch.setattr(bc_module, "config", FakeConfig(**kw))


def current_page():
    return {
        "#userid": MagicMock(name="userid"),
        "#password": MagicMock(name="password"),
        "#loginButton": MagicMock(name="loginButton"),
    }


def test_fills_new_userid_field_and_does_not_submit_by_default(controller, monkeypatch):
    use_config(monkeypatch)
    page = current_page()
    controller.driver = make_driver(page, ["verified"])

    assert controller.auto_login() is True

    page["#userid"].send_keys.assert_called_once_with("1234567890123456")
    page["#password"].send_keys.assert_called_once_with("secret")
    page["#loginButton"].click.assert_not_called()


def test_falls_back_to_name_attribute_selectors(controller, monkeypatch):
    use_config(monkeypatch)
    user = MagicMock(name="user")
    pwd = MagicMock(name="pwd")
    page = {"input[name='Username']": user, "input[name='Password']": pwd}
    controller.driver = make_driver(page, ["absent"])

    assert controller.auto_login() is True

    user.send_keys.assert_called_once_with("1234567890123456")
    pwd.send_keys.assert_called_once_with("secret")


def test_auto_submit_waits_for_altcha_then_clicks_login(controller, monkeypatch):
    use_config(monkeypatch, auto_submit=True)
    controller.ALTCHA_TIMEOUT = 5
    page = current_page()
    controller.driver = make_driver(page, ["pending", "pending", "verified"])

    assert controller.auto_login() is True

    page["#loginButton"].click.assert_called_once()


def test_auto_submit_skipped_when_altcha_never_verifies(controller, monkeypatch):
    use_config(monkeypatch, auto_submit=True)
    page = current_page()
    controller.driver = make_driver(page, ["pending"])

    assert controller.auto_login() is True

    page["#userid"].send_keys.assert_called_once()
    page["#loginButton"].click.assert_not_called()


def test_auto_submit_when_page_has_no_captcha(controller, monkeypatch):
    use_config(monkeypatch, auto_submit=True)
    page = current_page()
    controller.driver = make_driver(page, ["absent"])

    assert controller.auto_login() is True

    page["#loginButton"].click.assert_called_once()


CHECKBOX = "altcha-widget input[type='checkbox']"


def page_with_altcha_checkbox(verifies_on_click=True):
    """Live page as of 2026-12: ALTCHA stays 'pending' until its checkbox is clicked."""
    page = current_page()
    checkbox = MagicMock(name="altcha_checkbox")
    checkbox.is_selected.return_value = False
    page[CHECKBOX] = checkbox
    driver = make_driver(page, ["pending"])

    def run_script(script, *args):
        return "verified" if (verifies_on_click and checkbox.click.called) else "pending"

    driver.execute_script.side_effect = run_script
    return page, driver


def test_auto_submit_ticks_altcha_checkbox_then_clicks_login(controller, monkeypatch):
    use_config(monkeypatch, auto_submit=True)
    page, controller.driver = page_with_altcha_checkbox()

    assert controller.auto_login() is True

    page[CHECKBOX].click.assert_called_once()
    page["#loginButton"].click.assert_called_once()


def test_altcha_checkbox_left_alone_when_auto_submit_off(controller, monkeypatch):
    use_config(monkeypatch, auto_submit=False)
    page, controller.driver = page_with_altcha_checkbox()

    assert controller.auto_login() is True

    page[CHECKBOX].click.assert_not_called()
    page["#loginButton"].click.assert_not_called()


def test_altcha_checkbox_not_clicked_when_already_verified(controller, monkeypatch):
    use_config(monkeypatch, auto_submit=True)
    page = current_page()
    checkbox = MagicMock(name="altcha_checkbox")
    page[CHECKBOX] = checkbox
    controller.driver = make_driver(page, ["verified"])

    assert controller.auto_login() is True

    checkbox.click.assert_not_called()
    page["#loginButton"].click.assert_called_once()


def test_no_submit_when_ticked_altcha_does_not_verify(controller, monkeypatch):
    use_config(monkeypatch, auto_submit=True)
    page, controller.driver = page_with_altcha_checkbox(verifies_on_click=False)

    assert controller.auto_login() is True

    page[CHECKBOX].click.assert_called_once()
    page["#loginButton"].click.assert_not_called()


def test_missing_username_field_does_not_fill_or_submit(controller, monkeypatch):
    use_config(monkeypatch, auto_submit=True)
    pwd = MagicMock(name="pwd")
    btn = MagicMock(name="btn")
    controller.driver = make_driver({"#password": pwd, "#loginButton": btn}, ["verified"])

    assert controller.auto_login() is False

    pwd.send_keys.assert_not_called()
    btn.click.assert_not_called()


def test_not_on_login_page_skips_filling(controller, monkeypatch):
    use_config(monkeypatch, auto_submit=True)
    page = current_page()
    controller.driver = make_driver(page, ["verified"], current_url="https://coretaxdjp.pajak.go.id/home")

    assert controller.auto_login() is True

    page["#userid"].send_keys.assert_not_called()


def test_restores_implicit_wait_after_field_lookup(controller, monkeypatch):
    use_config(monkeypatch)
    controller.driver = make_driver(current_page(), ["verified"])

    controller.auto_login()

    waits = [c.args[0] for c in controller.driver.implicitly_wait.call_args_list]
    assert waits and waits[0] == 0 and waits[-1] == BrowserController.IMPLICIT_WAIT_SECONDS
