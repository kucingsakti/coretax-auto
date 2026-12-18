"""Reading CoreTax's list table: cell text without the hidden column title.

Since 2026-12-18 every body cell starts with a hidden span.p-column-title
(the column name, shown in card view), and the header has a second row of
column filters; see docs/superpowers/specs/2026-12-18-coretax-ui-baru-design.md.
"""
import json
import shutil
import subprocess

import pytest

from src.actions import table_dom

HARNESS = """
var el = function (text, titles) { return {textContent: text, querySelectorAll: function () { return titles || []; }}; };
var row = function (cells) { return {children: cells}; };
global.document = {querySelector: function (sel) {
    if (sel === 'table thead tr') { return row([el(' '), el(' Nama Pembeli '), el('Referensi')]); }
    return null;
}};
var out = (function () { SCRIPT
    return {
        plain: cellText(el('  REF-1 ')),
        titled: cellText(el('Nama Pembeli PT Contoh', [el('Nama Pembeli')])),
        missing: cellText(null),
        headers: headerTexts(document)
    };
})();
console.log(JSON.stringify(out));
"""


def test_cell_text_and_headers_in_node():
    if not shutil.which("node"):
        pytest.skip("node not installed")
    js = HARNESS.replace("SCRIPT", table_dom.TABLE_JS)
    result = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "plain": "REF-1",
        "titled": "PT Contoh",
        "missing": "",
        "headers": ["", "Nama Pembeli", "Referensi"],
    }


def test_row_pdf_button_includes_the_new_export_button():
    assert 'button[aria-label="Ekspor ke PDF"]' in table_dom.ROW_PDF_BUTTON
    assert '[id="DownloadButton"]' in table_dom.ROW_PDF_BUTTON


@pytest.mark.parametrize("module", ["get_data", "download_pdf", "cek_import_coretax"])
def test_table_readers_use_cell_text(module):
    import importlib

    src = importlib.import_module(f"src.actions.{module}")
    text = open(src.__file__, encoding="utf-8").read()
    assert "TABLE_JS" in text and "cellText(" in text
    assert ".textContent.trim() : ''" not in text and "rowData[header] = cell.textContent" not in text
