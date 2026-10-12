# Network Capture Troubleshooting Guide

## Problem: Response tidak tertangkap (Timeout)

### Gejala
```
WARNING | Timeout waiting for response matching: outputinvoice/list
WARNING | No response received for page 1
```

### Penyebab Umum

1. **Request belum terjadi saat mulai menunggu**
   - Halaman sudah dimuat sebelum action dijalankan
   - Data sudah ada di tabel tanpa request baru

2. **Response interceptor tidak bekerja**
   - Selenium Wire tidak terkonfigurasi dengan benar
   - Browser tidak menggunakan Selenium Wire

3. **URL pattern tidak cocok**
   - API endpoint berbeda dari yang diharapkan
   - Query parameters mengubah URL

### Solusi

#### 1. Jalankan Debug Script

```bash
python debug_network.py
```

Script ini akan:
- Menampilkan semua request yang tertangkap
- Mengecek apakah invoice list request ada
- Menampilkan struktur response
- Membantu identifikasi masalah

#### 2. Manual Trigger Request

Sebelum menjalankan action:
1. Buka halaman invoice list
2. Klik tombol Search/Filter untuk trigger request baru
3. Atau ubah pagination untuk trigger request
4. Baru jalankan action Get Data

#### 3. Cek Request History

Tambahkan kode debug di `get_data.py`:

```python
# Setelah line: log.info(f"Monitoring API: {api_url}")
if hasattr(self.browser_controller.driver, 'requests'):
    all_requests = [req.url for req in self.browser_controller.driver.requests]
    log.info(f"Total requests in history: {len(all_requests)}")
    
    matching = [url for url in all_requests if api_url_pattern in url]
    log.info(f"Matching requests: {len(matching)}")
    if matching:
        log.info(f"Sample: {matching[0]}")
```

#### 4. Gunakan Fallback Method

Jika network capture tidak bekerja, sistem akan otomatis fallback ke HTML table extraction. Pastikan fallback bekerja dengan:

```python
# Force fallback dengan set browser_controller = None
action = GetDataAction(
    tax_type=TaxType.PAJAK_KELUARAN,
    driver=driver,
    output_format="json",
    browser_controller=None  # Force fallback
)
```

## Problem: Zstandard Compression Error

### Gejala
```
First 2 bytes (hex): 28b5
Content-Encoding header: zstd
Zstandard not installed! Install with: pip install zstandard
```

### Penyebab
CoreTax API menggunakan Zstandard (zstd) compression, tapi library belum terinstall.

### Solusi

**Install zstandard:**

```bash
pip install zstandard
```

Atau install semua dependencies:

```bash
pip install -r requirements.txt
```

Lihat [INSTALL_ZSTANDARD.md](../INSTALL_ZSTANDARD.md) untuk detail lengkap.

## Problem: Encoding Error (utf-8 codec can't decode)

### Gejala
```
ERROR | Error processing response: 'utf-8' codec can't decode byte 0xb5 in position 1
```

### Penyebab
- Response body di-compress (zstd, gzip, deflate, brotli)
- Encoding bukan UTF-8

### Solusi

**Sudah diperbaiki otomatis!** Sistem sekarang:
- ✓ Auto-detect compression (zstd, gzip, deflate, brotli)
- ✓ Auto-decompress response
- ✓ Try multiple encodings (utf-8, latin-1, iso-8859-1, cp1252)

Jika masih error, jalankan debug script:

```bash
python debug_response_body.py
```

Script ini akan:
- Mendeteksi jenis compression
- Mencoba decompress
- Mencoba berbagai encoding
- Menampilkan struktur response

## Problem: Response tertangkap tapi data kosong

### Gejala
```
INFO | Response received: 200
INFO | No data found on page 1
```

### Penyebab
- Struktur response JSON berbeda dari yang diharapkan
- Data ada di key lain selain `Payload.Data`

### Solusi

1. **Cek struktur response dengan debug script**

```bash
python debug_response_body.py
```

2. **Update `_extract_data_from_response()` method**

Jika struktur berbeda, tambahkan pattern baru:

```python
def _extract_data_from_response(self, response_json: dict) -> List[Dict]:
    # Tambahkan pattern baru di sini
    if 'YourCustomKey' in response_json:
        data = response_json['YourCustomKey']['YourDataKey']
    # ... existing code
```

3. **Log response structure**

Tambahkan di method `_extract_data_from_response()`:

```python
log.info(f"Response keys: {list(response_json.keys())}")
log.info(f"Response structure: {json.dumps(response_json, indent=2)[:500]}")
```

## Problem: Pagination tidak bekerja

### Gejala
```
INFO | No next page button found
```

### Penyebab
- Selector tombol next tidak cocok
- Tombol disabled tapi tidak terdeteksi
- Tombol tidak visible

### Solusi

1. **Inspect tombol pagination di browser**
   - Buka DevTools (F12)
   - Inspect tombol "Next"
   - Catat selector yang digunakan

2. **Tambahkan selector baru**

Edit `_click_next_page()` method:

```python
next_button_selectors = [
    'button.p-paginator-next:not(.p-disabled)',
    'your-custom-selector-here',  # Tambahkan di sini
    # ... existing selectors
]
```

3. **Test manual click**

Di console browser:
```javascript
document.querySelector('button.p-paginator-next').click()
```

## Problem: Selenium Wire tidak bekerja

### Gejala
```
Driver does not have 'requests' attribute
```

### Penyebab
- Selenium Wire tidak terinstall
- Browser tidak diluncurkan dengan Selenium Wire

### Solusi

1. **Install Selenium Wire**

```bash
pip install selenium-wire
```

2. **Cek import di browser_controller.py**

```python
from seleniumwire import webdriver  # Harus seleniumwire, bukan selenium
```

3. **Cek browser launch**

Pastikan menggunakan:
```python
self.driver = uc.Chrome(
    options=options,
    seleniumwire_options=seleniumwire_options,  # Harus ada
    # ...
)
```

## Tips Debugging

### 1. Enable Debug Logging

Edit `config/settings.yaml`:
```yaml
app:
  log_level: "DEBUG"  # Change from INFO to DEBUG
```

### 2. Monitor Network di Browser DevTools

1. Buka DevTools (F12)
2. Tab Network
3. Filter: `outputinvoice/list` atau `inputinvoice/list`
4. Lihat request/response saat klik pagination

### 3. Test dengan API sederhana

```python
# Test dengan API publik
browser.navigate("https://jsonplaceholder.typicode.com/posts")
time.sleep(3)

# Cek apakah request tertangkap
if hasattr(browser.driver, 'requests'):
    print(f"Requests: {len(browser.driver.requests)}")
```

### 4. Manual Test Response Interceptor

```python
def test_interceptor(request, response):
    print(f"Intercepted: {request.url}")

browser.driver.response_interceptor = test_interceptor
browser.navigate("https://example.com")
```

## Kontak Support

Jika masalah masih berlanjut:
1. Jalankan `debug_network.py` dan simpan output
2. Cek log file di `logs/`
3. Screenshot error message
4. Buat issue dengan informasi lengkap
