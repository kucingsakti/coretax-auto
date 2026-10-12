# Network Capture Quick Start

## Apa itu Network Capture?

Network capture adalah fitur untuk menangkap response API langsung dari browser, sehingga data extraction lebih cepat dan reliable dibanding parsing HTML.

## Quick Test

### 1. Install Dependencies

```bash
pip install selenium-wire
```

### 2. Test Network Capture

```bash
python debug_network.py
```

### 3. Ikuti Instruksi

1. Browser akan terbuka
2. Login ke CoreTax
3. Buka halaman Pajak Keluaran atau Pajak Masukan
4. Press Enter di terminal
5. Lihat hasil diagnosis

## Expected Results

### ✓ Success (Network Capture Working)

```
✓ Browser launched
✓ Total requests captured: 50
✓ Pajak Keluaran requests: 1
✓ Found response for outputinvoice/list
   Response keys: ['Payload', 'Status', 'Message']
   ✓ Found Payload.Data structure
   Data items: 10
```

### ✗ Failed (Network Capture Not Working)

```
✗ Driver does not have 'requests' attribute
✗ No response found for outputinvoice/list
```

## Jika Gagal

### Solusi 1: Reinstall Selenium Wire

```bash
pip uninstall selenium-wire
pip install selenium-wire
```

### Solusi 2: Gunakan HTML Extraction (Fallback)

Sistem akan otomatis fallback ke HTML extraction jika network capture gagal. Tidak perlu konfigurasi tambahan.

### Solusi 3: Manual Trigger

1. Buka halaman invoice list
2. Klik tombol "Search" atau "Filter"
3. Tunggu tabel load
4. Jalankan action "Get Data"

## Cara Menggunakan

### Via GUI

1. Launch aplikasi: `python main.py`
2. Pilih Tax Type (Pajak Keluaran/Masukan)
3. Pilih Action: "Get Data (JSON)" atau "Get Data (XLSX)"
4. Klik "Start"
5. Sistem otomatis:
   - Menangkap API response
   - Klik pagination next
   - Mengumpulkan semua data
   - Menyimpan ke file

### Via Code

```python
from src.core.browser_controller import BrowserController
from src.actions.get_data import GetDataAction
from src.models.enums import TaxType

# Launch browser
browser = BrowserController()
browser.launch()

# Create action
action = GetDataAction(
    tax_type=TaxType.PAJAK_KELUARAN,
    driver=browser.get_page(),
    output_format="json",
    browser_controller=browser  # Enable network capture
)

# Execute
success = action.execute()

# Close
browser.close()
```

## Features

### ✓ Automatic Pagination
- Otomatis klik tombol "Next"
- Mengumpulkan data dari semua halaman
- Berhenti saat tidak ada halaman berikutnya

### ✓ Smart Fallback
- Jika network capture gagal → HTML extraction
- Jika pagination gagal → data halaman saat ini
- Jika parsing gagal → error message jelas

### ✓ Progress Tracking
- Real-time progress bar
- Log detail di console
- Status setiap halaman

## Troubleshooting

### Problem: "Timeout waiting for response"

**Penyebab:** Request belum terjadi

**Solusi:**
1. Klik tombol Search/Filter di halaman CoreTax
2. Atau refresh halaman
3. Tunggu tabel load
4. Jalankan action lagi

### Problem: "No data found"

**Penyebab:** Response structure berbeda

**Solusi:**
1. Jalankan `debug_network.py`
2. Lihat "Response keys"
3. Update `_extract_data_from_response()` jika perlu

### Problem: "Pagination not working"

**Penyebab:** Selector tombol next tidak cocok

**Solusi:**
1. Inspect tombol next di browser
2. Tambahkan selector di `_click_next_page()`

## Performance

### Network Capture
- ⚡ Cepat: ~2 detik per halaman
- ✓ Reliable: Data langsung dari API
- ✓ Complete: Semua field tersedia

### HTML Extraction (Fallback)
- 🐌 Lambat: ~5 detik per halaman
- ~ Depends: Tergantung struktur HTML
- ~ Limited: Hanya field yang visible

## Next Steps

1. ✓ Test dengan `debug_network.py`
2. ✓ Jalankan via GUI
3. ✓ Cek hasil di folder `data/json` atau `data/xlsx`
4. ✓ Baca troubleshooting guide jika ada masalah

## Documentation

- [Network Capture Guide](docs/NETWORK_CAPTURE_GUIDE.md)
- [Troubleshooting](docs/NETWORK_CAPTURE_TROUBLESHOOTING.md)
- [Selenium Wire Setup](docs/SELENIUM_WIRE_SETUP.md)

## Support

Jika masih ada masalah:
1. Jalankan `debug_network.py` dan simpan output
2. Cek log file di `logs/`
3. Buat issue dengan informasi lengkap
