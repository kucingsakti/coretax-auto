"""Cek NIK/NPWP through the CoreTax getTaxpayerDetail API, with the e-Bupot form as fallback.

Spec: docs/superpowers/specs/2026-12-14-cek-nik-npwp-api-design.md. All IDs are synthetic.
"""
import time
from unittest.mock import MagicMock

import pytest

import src.actions.cek_nik_npwp as nik_mod
from src.actions.cek_nik_npwp import CekNikNpwpAction
from src.actions.taxpayer_api import TaxpayerApi


def nik(i):
    return "32012345678%05d" % i


class FakeApi:
    """Stands in for TaxpayerApi; answers from `known` ({id: (name, status_wp)}) or `script`."""

    instances = []

    def __init__(self, driver, known=None, script=None, capture=True, auth=True, events=None, full=None):
        self.driver = driver
        self.known = known or {}
        self.script = list(script or [])
        self.capture = capture
        self.auth = auth
        self.events = events if events is not None else []
        self.calls = []
        self.full = full or {}  # id -> full name from search/nik; missing id = error
        self.name_calls = []
        FakeApi.instances.append(self)

    failed = staticmethod(TaxpayerApi.failed)

    def install_capture(self):
        self.events.append("install_capture")
        return self.capture

    def wait_for_auth(self, timeout=15.0, should_stop=None):
        self.should_stop = should_stop
        if callable(self.auth):
            return self.auth()
        return self.auth

    def full_names(self, ids):
        self.name_calls.append(list(ids))
        return [{"id": i, "name": self.full.get(i, ""), "error": None if i in self.full else "HTTP 500"} for i in ids]

    def lookup(self, ids):
        self.calls.append(list(ids))
        if self.script:
            answer = self.script.pop(0)
            if answer is not None:
                return answer
        found = [{"id": i, "name": self.known[i][0], "status_wp": self.known[i][1]} for i in ids if i in self.known]
        return {"status": 200, "found": found, "error": None}


FAIL = {"status": 401, "found": [], "error": "HTTP 401"}


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda *_: None)
    FakeApi.instances = []


def use_fake_api(monkeypatch, **kwargs):
    monkeypatch.setattr(nik_mod, "TaxpayerApi", lambda driver: FakeApi(driver, **kwargs))


def action_for(rows, driver=None, use_api=True):
    action = CekNikNpwpAction(None, driver or MagicMock(), rows, use_api=use_api)
    action.progress_messages = []
    action.set_progress_callback(lambda msg, pct: action.progress_messages.append(msg))
    return action


def record_form(monkeypatch, result=True):
    """Replace the e-Bupot form loop; returns the list of pending pairs it received."""
    received = []

    def fake_form(self, pending):
        received.extend(pending)
        return result

    monkeypatch.setattr(CekNikNpwpAction, "_validate_via_form", fake_form)
    return received


def pending_row(i, **extra):
    row = {"nik": nik(i), "npwp": "", "status": "Pending", "nama": "", "status_wp": ""}
    row.update(extra)
    return row


def test_api_marks_found_valid_and_missing_invalid(monkeypatch):
    use_fake_api(monkeypatch, known={nik(1): ("BUDI", "INACTIVE")})
    form = record_form(monkeypatch)
    rows = [pending_row(1), pending_row(2, nama="LAMA", status_wp="ACTIVE")]
    action = action_for(rows)
    assert action.execute() is True
    assert (rows[0]["status"], rows[0]["nama"], rows[0]["status_wp"]) == ("Valid", "BUDI", "INACTIVE")
    assert (rows[1]["status"], rows[1]["nama"], rows[1]["status_wp"]) == ("Invalid", "", "")
    assert form == []
    assert action.progress_messages[-1] == "Selesai: 1 valid, 1 invalid, 0 error dari 2 data"


def test_api_sends_500_per_request(monkeypatch):
    use_fake_api(monkeypatch)
    record_form(monkeypatch)
    rows = [pending_row(i) for i in range(1250)]
    assert action_for(rows).execute() is True
    assert [len(c) for c in FakeApi.instances[0].calls] == [500, 500, 250]
    assert all(r["status"] == "Invalid" for r in rows)


def test_api_duplicate_id_fills_both_rows(monkeypatch):
    use_fake_api(monkeypatch, known={nik(1): ("BUDI", "ACTIVE")})
    record_form(monkeypatch)
    rows = [pending_row(1), pending_row(1)]
    assert action_for(rows).execute() is True
    assert FakeApi.instances[0].calls == [[nik(1)]]
    assert [r["status"] for r in rows] == ["Valid", "Valid"] and rows[1]["nama"] == "BUDI"


def test_api_sends_nik_when_both_present(monkeypatch):
    use_fake_api(monkeypatch)
    record_form(monkeypatch)
    rows = [pending_row(1, npwp="012345678901234")]
    assert action_for(rows).execute() is True
    assert FakeApi.instances[0].calls == [[nik(1)]]


def test_api_uses_npwp_when_nik_malformed(monkeypatch):
    use_fake_api(monkeypatch)
    record_form(monkeypatch)
    rows = [{"nik": "123", "npwp": "012345678901234", "status": "Pending", "nama": "", "status_wp": ""}]
    assert action_for(rows).execute() is True
    assert FakeApi.instances[0].calls == [["012345678901234"]]


def test_api_skips_valid_rows_and_keeps_status_wp(monkeypatch):
    use_fake_api(monkeypatch)
    record_form(monkeypatch)
    rows = [pending_row(1, status="Valid", nama="LAMA", status_wp="ACTIVE"), pending_row(2)]
    assert action_for(rows).execute() is True
    assert FakeApi.instances[0].calls == [[nik(2)]]
    assert (rows[0]["status"], rows[0]["nama"], rows[0]["status_wp"]) == ("Valid", "LAMA", "ACTIVE")


def test_api_malformed_row_invalid_without_request(monkeypatch):
    use_fake_api(monkeypatch)
    record_form(monkeypatch)
    rows = [{"nik": "123", "npwp": "", "status": "Pending", "nama": "", "status_wp": ""}, pending_row(2)]
    assert action_for(rows).execute() is True
    assert FakeApi.instances[0].calls == [[nik(2)]]
    assert rows[0]["status"] == "Invalid"


def test_only_valid_rows_never_ask_the_api(monkeypatch):
    use_fake_api(monkeypatch)
    form = record_form(monkeypatch)
    rows = [pending_row(1, status="Valid", nama="LAMA")]
    assert action_for(rows).execute() is True
    assert FakeApi.instances[0].calls == [] and form == []


def test_capture_installed_before_navigation(monkeypatch):
    events = []
    use_fake_api(monkeypatch, events=events)
    record_form(monkeypatch)
    driver = MagicMock()
    driver.get.side_effect = lambda url: events.append("get")
    assert action_for([pending_row(1)], driver=driver).execute() is True
    assert events[:2] == ["install_capture", "get"]


def test_api_retry_after_refresh_succeeds(monkeypatch):
    use_fake_api(monkeypatch, known={nik(1): ("BUDI", "ACTIVE")}, script=[FAIL])
    form = record_form(monkeypatch)
    driver = MagicMock()
    rows = [pending_row(1), pending_row(2)]
    assert action_for(rows, driver=driver).execute() is True
    assert driver.refresh.call_count == 1
    assert len(FakeApi.instances[0].calls) == 2
    assert [r["status"] for r in rows] == ["Valid", "Invalid"] and form == []


def test_api_failure_after_retry_falls_back_for_rest(monkeypatch):
    use_fake_api(monkeypatch, script=[None, FAIL, FAIL])
    form = record_form(monkeypatch)
    rows = [pending_row(i) for i in range(750)]
    action = action_for(rows)
    assert action.execute() is True
    assert all(r["status"] == "Invalid" for r in rows[:500])
    assert all(r["status"] == "Pending" for r in rows[500:])
    assert [item["nik"] for item, _ in form] == [nik(i) for i in range(500, 750)]
    assert [id_number for _, id_number in form] == [nik(i) for i in range(500, 750)]
    assert "API CoreTax tidak tersedia, lanjut cara lama (form e-Bupot)" in action.progress_messages


def test_no_auth_falls_back_to_form_for_all(monkeypatch):
    use_fake_api(monkeypatch, auth=False)
    form = record_form(monkeypatch)
    rows = [pending_row(1), pending_row(2)]
    assert action_for(rows).execute() is True
    assert FakeApi.instances[0].calls == []
    assert [id_number for _, id_number in form] == [nik(1), nik(2)]


def test_capture_install_failure_uses_form(monkeypatch):
    use_fake_api(monkeypatch, capture=False)
    form = record_form(monkeypatch)
    rows = [pending_row(1)]
    assert action_for(rows).execute() is True
    assert FakeApi.instances[0].calls == [] and len(form) == 1


def test_stop_between_batches_leaves_rest_untouched(monkeypatch):
    use_fake_api(monkeypatch)
    form = record_form(monkeypatch)
    rows = [pending_row(i) for i in range(750)]
    action = action_for(rows)
    original = FakeApi.lookup

    def lookup_then_stop(self, ids):
        answer = original(self, ids)
        action.set_stop_flag(True)
        return answer

    monkeypatch.setattr(FakeApi, "lookup", lookup_then_stop)
    assert action.execute() is False
    assert len(FakeApi.instances[0].calls) == 1
    assert all(r["status"] == "Pending" for r in rows[500:]) and form == []
    assert action.progress_messages[-1] == "Proses dihentikan oleh user"


def test_form_abort_makes_execute_fail(monkeypatch):
    use_fake_api(monkeypatch, auth=False)
    record_form(monkeypatch, result=False)
    assert action_for([pending_row(1)]).execute() is False


def test_use_api_false_never_creates_api(monkeypatch):
    use_fake_api(monkeypatch)
    form = record_form(monkeypatch)
    assert action_for([pending_row(1)], use_api=False).execute() is True
    assert FakeApi.instances == [] and len(form) == 1


def test_use_api_none_follows_config(monkeypatch):
    real_get = nik_mod.config.get
    monkeypatch.setattr(
        nik_mod.config, "get",
        lambda key, default=None: False if key == "validation.use_api" else real_get(key, default),
    )
    assert CekNikNpwpAction(None, MagicMock(), [], use_api=None).use_api is False
    assert CekNikNpwpAction(None, MagicMock(), [], use_api=True).use_api is True


def test_api_logs_no_names(monkeypatch):
    from src.utils.logger import log

    lines = []
    sink = log.add(lambda message: lines.append(str(message)), level="DEBUG")
    try:
        use_fake_api(monkeypatch, known={nik(1): ("BUDI SANTOSO", "ACTIVE")})
        record_form(monkeypatch)
        assert action_for([pending_row(1)]).execute() is True
    finally:
        log.remove(sink)
    assert lines and not any("BUDI SANTOSO" in line for line in lines)


def test_refresh_error_falls_back_to_form(monkeypatch):
    use_fake_api(monkeypatch, script=[FAIL])
    form = record_form(monkeypatch)
    driver = MagicMock()
    driver.refresh.side_effect = RuntimeError("document unloaded")
    rows = [pending_row(1), pending_row(2)]
    action = action_for(rows, driver=driver)
    assert action.execute() is True
    assert all(r["status"] == "Pending" for r in rows)
    assert [id_number for _, id_number in form] == [nik(1), nik(2)]


def test_auth_wait_gets_stop_check_and_stop_is_not_fallback(monkeypatch):
    holder = {}

    def stop_while_waiting():
        holder["action"].set_stop_flag(True)
        return False

    use_fake_api(monkeypatch, auth=stop_while_waiting)
    form = record_form(monkeypatch)
    rows = [pending_row(1)]
    action = holder["action"] = action_for(rows)
    assert action.execute() is False
    api = FakeApi.instances[0]
    assert api.should_stop is not None and api.should_stop() is True
    assert form == [] and rows[0]["status"] == "Pending"
    assert action.progress_messages[-1] == "Proses dihentikan oleh user"


def record_sleeps(monkeypatch):
    sleeps = []

    def fake_sleep(self, seconds, slice_seconds=0.2):
        sleeps.append(seconds)
        return self.is_stop_requested()

    monkeypatch.setattr(CekNikNpwpAction, "_sleep_unless_stopped", fake_sleep)
    return sleeps


def test_api_path_skips_fixed_page_wait_and_waits_0_2_between_batches(monkeypatch):
    use_fake_api(monkeypatch)
    record_form(monkeypatch)
    sleeps = record_sleeps(monkeypatch)
    rows = [pending_row(i) for i in range(1250)]
    assert action_for(rows).execute() is True
    assert sleeps == [0.2, 0.2]


def test_form_path_keeps_fixed_page_wait(monkeypatch):
    record_form(monkeypatch)
    sleeps = record_sleeps(monkeypatch)
    assert action_for([pending_row(1)], use_api=False).execute() is True
    assert sleeps == [3]


# --- full names of individuals (getTaxpayerDetail masks them) ----------------

MASKED = "BU** SA*****"


def test_masked_name_is_replaced_by_full_name(monkeypatch):
    use_fake_api(monkeypatch, known={nik(1): (MASKED, "INACTIVE")}, full={nik(1): "BUDI SANTOSO"})
    form = record_form(monkeypatch)
    rows = [pending_row(1)]
    action = action_for(rows)
    assert action.execute() is True
    assert (rows[0]["status"], rows[0]["nama"], rows[0]["status_wp"]) == ("Valid", "BUDI SANTOSO", "INACTIVE")
    assert FakeApi.instances[0].name_calls == [[nik(1)]] and form == []
    assert action.progress_messages[-1] == "Selesai: 1 valid, 0 invalid, 0 error dari 1 data"


def test_unmasked_names_never_call_search_nik(monkeypatch):
    use_fake_api(monkeypatch, known={nik(1): ("PT CONTOH", "ACTIVE")})
    record_form(monkeypatch)
    rows = [pending_row(1), pending_row(2)]
    assert action_for(rows).execute() is True
    assert FakeApi.instances[0].name_calls == []
    assert rows[0]["nama"] == "PT CONTOH" and rows[1]["status"] == "Invalid"


def test_names_are_asked_25_at_a_time(monkeypatch):
    known = {nik(i): (MASKED, "ACTIVE") for i in range(60)}
    use_fake_api(monkeypatch, known=known, full={nik(i): "NAMA %d" % i for i in range(60)})
    record_form(monkeypatch)
    rows = [pending_row(i) for i in range(60)]
    assert action_for(rows).execute() is True
    assert [len(c) for c in FakeApi.instances[0].name_calls] == [25, 25, 10]
    assert [r["nama"] for r in rows] == ["NAMA %d" % i for i in range(60)]


def test_failed_full_name_goes_to_form_never_masked(monkeypatch):
    known = {nik(1): (MASKED, "ACTIVE"), nik(2): (MASKED, "INACTIVE")}
    use_fake_api(monkeypatch, known=known, full={nik(1): "BUDI SANTOSO"})
    form = record_form(monkeypatch)
    rows = [pending_row(1), pending_row(2, nama="LAMA")]
    action = action_for(rows)
    assert action.execute() is True
    assert rows[0]["nama"] == "BUDI SANTOSO"
    assert [id_number for _, id_number in form] == [nik(2)]
    assert rows[1]["nama"] == "LAMA" and rows[1]["status"] == "Pending" and rows[1]["status_wp"] == "INACTIVE"
    assert "Nama lengkap tidak tersedia untuk 1 nomor, dicek lewat form e-Bupot" in action.progress_messages
    assert not any("*" in (r.get("nama") or "") for r in rows)


def test_masked_answer_from_search_nik_goes_to_form(monkeypatch):
    use_fake_api(monkeypatch, known={nik(1): (MASKED, "ACTIVE")}, full={nik(1): "BU** SANTOSO"})
    form = record_form(monkeypatch)
    rows = [pending_row(1)]
    assert action_for(rows).execute() is True
    assert [id_number for _, id_number in form] == [nik(1)] and rows[0]["nama"] == ""


def test_duplicate_masked_id_asked_once_fills_both(monkeypatch):
    use_fake_api(monkeypatch, known={nik(1): (MASKED, "ACTIVE")}, full={nik(1): "BUDI SANTOSO"})
    record_form(monkeypatch)
    rows = [pending_row(1), pending_row(1)]
    assert action_for(rows).execute() is True
    assert FakeApi.instances[0].name_calls == [[nik(1)]]
    assert [r["nama"] for r in rows] == ["BUDI SANTOSO", "BUDI SANTOSO"]


def test_valid_row_with_masked_name_is_checked_again(monkeypatch):
    use_fake_api(monkeypatch, known={nik(1): (MASKED, "ACTIVE")}, full={nik(1): "BUDI SANTOSO"})
    record_form(monkeypatch)
    rows = [pending_row(1, status="Valid", nama=MASKED, status_wp="ACTIVE"),
            pending_row(2, status="Valid", nama="SUDAH LENGKAP", status_wp="ACTIVE")]
    action = action_for(rows)
    assert action.execute() is True
    assert FakeApi.instances[0].calls == [[nik(1)]]
    assert rows[0]["nama"] == "BUDI SANTOSO" and rows[1]["nama"] == "SUDAH LENGKAP"
    assert action.progress_messages[-1] == "Selesai: 2 valid, 0 invalid, 0 error dari 2 data"


def test_valid_row_with_masked_name_goes_to_form_when_api_off(monkeypatch):
    form = record_form(monkeypatch)
    rows = [pending_row(1, status="Valid", nama=MASKED)]
    assert action_for(rows, use_api=False).execute() is True
    assert [id_number for _, id_number in form] == [nik(1)]


def test_stop_while_fetching_names_leaves_rows_untouched(monkeypatch):
    known = {nik(i): (MASKED, "ACTIVE") for i in range(60)}
    use_fake_api(monkeypatch, known=known, full={nik(i): "NAMA %d" % i for i in range(60)})
    form = record_form(monkeypatch)
    rows = [pending_row(i) for i in range(60)]
    action = action_for(rows)
    original = FakeApi.full_names

    def names_then_stop(self, ids):
        answer = original(self, ids)
        action.set_stop_flag(True)
        return answer

    monkeypatch.setattr(FakeApi, "full_names", names_then_stop)
    assert action.execute() is False
    assert len(FakeApi.instances[0].name_calls) == 1
    assert [r["nama"] for r in rows[:25]] == ["NAMA %d" % i for i in range(25)]
    assert all(r["status"] == "Pending" and r["nama"] == "" for r in rows[25:]) and form == []
    assert action.progress_messages[-1] == "Proses dihentikan oleh user"


def test_full_names_never_logged(monkeypatch):
    from src.utils.logger import log

    lines = []
    sink = log.add(lambda message: lines.append(str(message)), level="DEBUG")
    try:
        use_fake_api(monkeypatch, known={nik(1): (MASKED, "ACTIVE")}, full={nik(1): "BUDI SANTOSO"})
        record_form(monkeypatch)
        assert action_for([pending_row(1)]).execute() is True
    finally:
        log.remove(sink)
    assert lines and not any("BUDI SANTOSO" in line or MASKED in line for line in lines)


def test_form_invalid_after_name_failure_clears_status_wp(monkeypatch):
    use_fake_api(monkeypatch, known={nik(1): (MASKED, "ACTIVE")})  # search/nik fails for nik(1)
    monkeypatch.setattr(CekNikNpwpAction, "validate_id_on_website", lambda self, *a, **k: ("Invalid", None))
    rows = [pending_row(1)]
    assert action_for(rows).execute() is True
    assert (rows[0]["status"], rows[0]["nama"], rows[0]["status_wp"]) == ("Invalid", "", "")


def test_form_valid_after_name_failure_keeps_status_wp(monkeypatch):
    use_fake_api(monkeypatch, known={nik(1): (MASKED, "INACTIVE")})
    monkeypatch.setattr(CekNikNpwpAction, "validate_id_on_website", lambda self, *a, **k: ("Valid", "BUDI SANTOSO"))
    rows = [pending_row(1)]
    assert action_for(rows).execute() is True
    assert (rows[0]["status"], rows[0]["nama"], rows[0]["status_wp"]) == ("Valid", "BUDI SANTOSO", "INACTIVE")


def test_all_names_failing_refreshes_and_retries_once(monkeypatch):
    use_fake_api(monkeypatch, known={nik(1): (MASKED, "ACTIVE"), nik(2): (MASKED, "ACTIVE")},
                 full={nik(1): "BUDI SANTOSO", nik(2): "SITI AMINAH"})
    form = record_form(monkeypatch)
    original = FakeApi.full_names
    tries = []

    def fail_first(self, ids):
        tries.append(list(ids))
        if len(tries) == 1:
            return [{"id": i, "name": "", "error": "HTTP 401"} for i in ids]
        return original(self, ids)

    monkeypatch.setattr(FakeApi, "full_names", fail_first)
    driver = MagicMock()
    rows = [pending_row(1), pending_row(2)]
    assert action_for(rows, driver=driver).execute() is True
    assert driver.refresh.call_count == 1 and len(tries) == 2
    assert [r["nama"] for r in rows] == ["BUDI SANTOSO", "SITI AMINAH"] and form == []


def test_partial_name_failure_does_not_refresh(monkeypatch):
    use_fake_api(monkeypatch, known={nik(1): (MASKED, "ACTIVE"), nik(2): (MASKED, "ACTIVE")},
                 full={nik(1): "BUDI SANTOSO"})
    form = record_form(monkeypatch)
    driver = MagicMock()
    rows = [pending_row(1), pending_row(2)]
    assert action_for(rows, driver=driver).execute() is True
    assert driver.refresh.call_count == 0
    assert [id_number for _, id_number in form] == [nik(2)]


def test_name_failure_then_batch_fallback_sends_both_to_form(monkeypatch):
    known = {nik(i): (MASKED, "ACTIVE") for i in range(2)}
    use_fake_api(monkeypatch, known=known, script=[None, FAIL, FAIL])  # batch 2 fails twice; no full names
    form = record_form(monkeypatch)
    rows = [pending_row(i) for i in range(600)]
    assert action_for(rows).execute() is True
    sent = [id_number for _, id_number in form]
    assert sorted(sent) == sorted([nik(i) for i in range(500, 600)] + [nik(0), nik(1)])
    assert len(sent) == len(set(sent))
    assert not any("*" in (r.get("nama") or "") for r in rows)


# --- progress percentages never go backwards ---------------------------------

def run_with_percentages(rows, use_api=True):
    action = CekNikNpwpAction(None, MagicMock(), rows, use_api=use_api)
    steps = []
    action.set_progress_callback(lambda msg, pct: steps.append((pct, msg)))
    ok = action.execute()
    return ok, steps


def assert_never_backwards(steps):
    pcts = [p for p, _ in steps]
    assert pcts == sorted(pcts), steps


def test_progress_never_goes_back_while_fetching_names(monkeypatch):
    known = {nik(i): (MASKED, "ACTIVE") for i in range(0, 600, 2)}
    use_fake_api(monkeypatch, known=known, full={i: "NAMA" for i in known})
    record_form(monkeypatch)
    ok, steps = run_with_percentages([pending_row(i) for i in range(600)])
    assert ok is True
    assert_never_backwards(steps)
    assert any(m.startswith("Mengambil nama lengkap") for _, m in steps)
    api_steps = [p for p, m in steps if m.startswith(("Validasi API", "Mengambil nama lengkap"))]
    assert api_steps[-1] == 90 and steps[-1][0] == 100


def test_progress_never_goes_back_into_the_form(monkeypatch):
    use_fake_api(monkeypatch, known={nik(1): (MASKED, "ACTIVE")})  # search/nik fails → form
    monkeypatch.setattr(CekNikNpwpAction, "validate_id_on_website", lambda self, *a, **k: ("Valid", "BUDI"))
    ok, steps = run_with_percentages([pending_row(1), pending_row(2)])
    assert ok is True
    assert_never_backwards(steps)
    form_steps = [p for p, m in steps if m.startswith("Validasi 1/")]
    assert form_steps and form_steps[0] >= 90


def test_progress_never_goes_back_after_batch_fallback(monkeypatch):
    use_fake_api(monkeypatch, script=[None, FAIL, FAIL])
    monkeypatch.setattr(CekNikNpwpAction, "validate_id_on_website", lambda self, *a, **k: ("Invalid", None))
    ok, steps = run_with_percentages([pending_row(i) for i in range(520)])
    assert ok is True
    assert_never_backwards(steps)


def test_form_only_progress_runs_from_10_to_95(monkeypatch):
    monkeypatch.setattr(CekNikNpwpAction, "validate_id_on_website", lambda self, *a, **k: ("Valid", "BUDI"))
    ok, steps = run_with_percentages([pending_row(i) for i in range(4)], use_api=False)
    assert ok is True
    assert_never_backwards(steps)
    form = [p for p, m in steps if m.startswith("Validasi ") and "/" in m]
    assert form[0] == 10 and form[-1] <= 95 and steps[-1][0] == 100
