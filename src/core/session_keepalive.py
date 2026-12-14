"""Keeps the CoreTax session from timing out while the app's browser is open.

CoreTax pages (home portal and e-Faktur alike) sign the user out after about
15 minutes without mouse or keyboard events on the page (checked 2026-12-14):
every 3 seconds they compare a `lastActivity-<user>` cookie against the
account's `inactivityTimeout`. The page's own SessionKeepAlive calls to the
server do not reset that timer, and neither do API requests, so the API-based
download and detail actions would let the session lapse mid-run or while the
user works in the app window.

The script below is registered once per browser with
Page.addScriptToEvaluateOnNewDocument, so it runs in every CoreTax page the
browser opens. It sends the page a mousemove, the same signal a small mouse
wiggle gives, shortly after load and then once a minute.
"""
from src.utils.logger import log

# Seconds between pokes; far below CoreTax's ~15 minute idle limit
KEEPALIVE_INTERVAL_SECONDS = 60
# First poke once the page's app has had time to start
KEEPALIVE_FIRST_POKE_SECONDS = 5

KEEPALIVE_SCRIPT = """
(function () {
  if (window.top !== window) return;
  if (location.hostname !== 'coretaxdjp.pajak.go.id') return;
  if (location.pathname.indexOf('/identityproviderportal') === 0) return;
  if (window.__coretaxAutoKeepAlive) return;
  window.__coretaxAutoKeepAlive = true;
  var poke = function () {
    var target = document.body || document.documentElement;
    if (target) target.dispatchEvent(new MouseEvent('mousemove', {bubbles: true, cancelable: true, view: window}));
  };
  setTimeout(poke, %d);
  setInterval(poke, %d);
})();
""" % (KEEPALIVE_FIRST_POKE_SECONDS * 1000, KEEPALIVE_INTERVAL_SECONDS * 1000)


def install_keepalive(driver) -> bool:
    """Run KEEPALIVE_SCRIPT in every page this browser opens; False if Chrome refused."""
    try:
        driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": KEEPALIVE_SCRIPT})
        log.info("Penjaga sesi CoreTax aktif (aktivitas tiap %d detik)" % KEEPALIVE_INTERVAL_SECONDS)
        return True
    except Exception as e:
        log.warning(f"Penjaga sesi CoreTax tidak terpasang, sesi bisa logout setelah 15 menit diam: {e}")
        return False
