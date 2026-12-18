"""Reading CoreTax's invoice list table in the page.

Since 2026-12-18 every body cell starts with a hidden span.p-column-title (the
column name, shown in card view), so a cell's textContent carries the column
name before the value. The header has a second row of column filters, and each
body row ends with a hidden card-expander cell. Columns are read from the first
header row only.
"""

# cellText(cell): the cell's text without its column title.
# headerTexts(root): texts of the first header row of the first table under root.
TABLE_JS = """
    var cellText = function (cell) {
        if (!cell) { return ''; }
        var value = cell.textContent;
        Array.prototype.forEach.call(cell.querySelectorAll('.p-column-title'), function (t) {
            value = value.replace(t.textContent, '');
        });
        return value.trim();
    };
    var headerTexts = function (root) {
        var row = (root || document).querySelector('table thead tr');
        return row ? Array.prototype.map.call(row.children, function (th) { return th.textContent.trim(); }) : [];
    };
"""

# A row's PDF button; since 2026-12-18 it is button[aria-label="Ekspor ke PDF"]
ROW_PDF_BUTTON = (
    '[id="DownloadButton"], button[aria-label="Ekspor ke PDF"], '
    'button[title*="Download"], button[title*="Unduh"], a[href*=".pdf"]'
)
