"""Tests for the CoreTax session keep-alive.

CoreTax signs the user out after about 15 minutes without mouse or keyboard
events on its pages. API calls do not count as activity, so the keep-alive
sends a mousemove to the page every minute.
"""
import json
import shutil
import subprocess
from unittest.mock import MagicMock

import pytest

import src.core.browser_controller as bc_mod
from src.core.browser_controller import BrowserController
from src.core.session_keepalive import KEEPALIVE_SCRIPT, install_keepalive


def test_install_registers_the_script_for_every_new_document():
    driver = MagicMock()

    assert install_keepalive(driver) is True
    driver.execute_cdp_cmd.assert_called_once_with(
        "Page.addScriptToEvaluateOnNewDocument", {"source": KEEPALIVE_SCRIPT}
    )


def test_install_returns_false_when_cdp_fails():
    driver = MagicMock()
    driver.execute_cdp_cmd.side_effect = RuntimeError("no cdp")

    assert install_keepalive(driver) is False


# --- the page script, run in Node with fake timers -------------------------

NODE_HARNESS = """
const script = %s;
const page = %s;
let pokes = 0;
const timers = [];
const target = {dispatchEvent(e) { if (e.type === 'mousemove' && e.bubbles) pokes++; return true; }};
global.window = {};
global.window.top = page.top ? global.window : {};
global.location = {hostname: page.hostname, pathname: page.pathname};
global.document = {readyState: 'complete', body: target, documentElement: target, addEventListener() {}};
global.MouseEvent = class { constructor(type, init) { this.type = type; this.bubbles = !!(init && init.bubbles); } };
global.setTimeout = (fn, ms) => { timers.push({fn, at: ms, every: 0}); };
global.setInterval = (fn, ms) => { timers.push({fn, at: ms, every: ms}); };
new Function(script)();
if (page.twice) new Function(script)();
// Advance a fake clock by `minutes`, firing due timers in order
const end = page.minutes * 60000;
for (let now = 0; now <= end; now += 1000) {
    for (const t of timers) {
        if (t.at !== null && t.at <= now) { t.fn(); t.at = t.every ? t.at + t.every : null; }
    }
}
console.log(JSON.stringify({pokes}));
"""


def run_page(tmp_path, hostname="coretaxdjp.pajak.go.id", pathname="/e-invoice-portal/id-ID/output-tax",
             top=True, minutes=20, twice=False):
    harness = tmp_path / "keepalive.js"
    page = {"hostname": hostname, "pathname": pathname, "top": top, "minutes": minutes, "twice": twice}
    harness.write_text(NODE_HARNESS % (json.dumps(KEEPALIVE_SCRIPT), json.dumps(page)))
    out = subprocess.run(["node", str(harness)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)["pokes"]


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")


@needs_node
def test_script_pokes_coretax_pages_every_minute(tmp_path):
    # 20 minutes: one poke shortly after load, then one a minute
    assert run_page(tmp_path, minutes=20) in (20, 21)


@needs_node
def test_script_never_leaves_a_15_minute_gap(tmp_path):
    assert run_page(tmp_path, minutes=2) >= 2


@needs_node
def test_script_ignores_other_sites(tmp_path):
    assert run_page(tmp_path, hostname="example.com") == 0


@needs_node
def test_script_leaves_the_login_page_alone(tmp_path):
    assert run_page(tmp_path, pathname="/identityproviderportal/Account/Login") == 0


@needs_node
def test_script_ignores_frames(tmp_path):
    assert run_page(tmp_path, top=False) == 0


@needs_node
def test_script_runs_once_per_page(tmp_path):
    assert run_page(tmp_path, minutes=20, twice=True) in (20, 21)


# --- BrowserController.launch() installs it -------------------------------


def _launch_with(monkeypatch, keep_alive):
    real_get = bc_mod.config.get
    monkeypatch.setattr(
        bc_mod.config, "get",
        lambda key, default=None: keep_alive if key == "coretax.keep_session_alive" else real_get(key, default),
    )
    bc = BrowserController()
    driver = MagicMock()

    def fake_launch(options):
        bc.driver = driver
        return True

    monkeypatch.setattr(bc, "_try_launch_undetected", fake_launch)
    monkeypatch.setattr(bc, "auto_login", lambda: True)
    assert bc.launch(use_proxy=False) is True
    return driver


def _keepalive_calls(driver):
    return [c for c in driver.execute_cdp_cmd.call_args_list
            if c.args and c.args[0] == "Page.addScriptToEvaluateOnNewDocument"]


def test_launch_installs_keepalive_by_default(monkeypatch):
    driver = _launch_with(monkeypatch, True)
    assert _keepalive_calls(driver) == [
        (("Page.addScriptToEvaluateOnNewDocument", {"source": KEEPALIVE_SCRIPT}),)
    ]


def test_launch_skips_keepalive_when_turned_off(monkeypatch):
    driver = _launch_with(monkeypatch, False)
    assert _keepalive_calls(driver) == []


def test_keep_session_alive_defaults_to_true():
    from src.core.config import Config

    c = Config()
    c._load_defaults()
    assert c.get("coretax.keep_session_alive") is True
