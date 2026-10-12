# Network Capture Guide

## Overview

Fitur network capture memungkinkan ekstraksi data langsung dari API response CoreTax menggunakan Selenium Wire. Metode ini lebih reliable dan cepat dibanding parsing HTML table.

## Cara Kerja

1. **Network Tracking**: Browser controller mengaktifkan network tracking saat browser diluncurkan
2. **Response Interception**: Semua response dari API `outputinvoice/list` dan `inputinvoice/list` ditangkap otomatis
3. **Pagination**: Sistem otomatis mengklik tombol "Next" dan menangkap response dari setiap halaman
4. **Data Aggregation**: Data dari semua halaman digabungkan sebelum disimpan

## Penggunaan

### Automatic (Default)

Saat menggunakan action "Get Data (JSON)" atau "Get Data (XLSX)", sistem akan otomatis menggunakan network capture jika browser_controller tersedia.

```python
# Di GUI, cukup pilih action GET_DATA_JSON atau GET_DATA_XLSX
# Sistem akan otomatis menggunakan network capture
```

### Manual

```python
from src.actions.get_data import GetDataAction
from src.models.enums import TaxType

# Buat action dengan browser_controller
action = GetDataAction(
    tax_type=TaxType.PAJAK_KELUARAN,
    driver=driver,
    output_format="json",
    browser_controller=browser_controller
)

# Execute akan otomatis menggunakan network capture
success = action.execute()
```

## API Endpoints

### Pajak Keluaran (Output Invoice)
- URL: `https://coretaxdjp.pajak.go.id/einvoiceportal/api/outputinvoice/list`
- Pattern: `outputinvoice/list`

### Pajak Masukan (Input Invoice)
- URL: `https://coretaxdjp.pajak.go.id/einvoiceportal/api/inputinvoice/list`
- Pattern: `inputinvoice/list`

## Pagination

Sistem mencari tombol pagination dengan selector berikut (berurutan):
1. `button.p-paginator-next:not(.p-disabled)`
2. `button[aria-label="Next Page"]:not([disabled])`
3. `a.p-paginator-next:not(.p-disabled)`
4. `.p-paginator-next:not(.p-disabled)`
5. `button[class*="next"]:not([disabled])`
6. `a[class*="next"]:not(.disabled)`
7. `.pagination .next:not(.disabled) a`
8. `button[aria-label*="next"]:not([disabled])`

Proses berhenti ketika:
- Tombol "Next" tidak ditemukan
- Tombol "Next" disabled
- Tidak ada data pada halaman
- Mencapai batas maksimal (100 halaman)
- User menekan tombol Stop

## Response Structure

Sistem mendukung berbagai struktur response JSON:
- `response.data` (array)
- `response.results` (array)
- `response.items` (array)
- `response.content` (array)
- Direct array response

## Fallback

Jika network capture gagal atau browser_controller tidak tersedia, sistem akan otomatis fallback ke metode HTML table extraction.

## Troubleshooting

### Response tidak tertangkap
- Pastikan browser diluncurkan dengan benar
- Cek log untuk memastikan network tracking enabled
- Verifikasi URL pattern sesuai dengan API endpoint

### Pagination tidak bekerja
- Cek selector tombol pagination di browser DevTools
- Tambahkan selector baru di method `_click_next_page()` jika perlu

### Data kosong
- Cek struktur response JSON di browser DevTools
- Update method `_extract_data_from_response()` sesuai struktur API

## Keuntungan Network Capture

1. **Lebih Cepat**: Tidak perlu menunggu rendering HTML
2. **Lebih Reliable**: Tidak terpengaruh perubahan struktur HTML
3. **Data Lengkap**: Mendapat data mentah dari API
4. **Pagination Otomatis**: Mengambil semua halaman secara otomatis
5. **Error Handling**: Fallback ke HTML extraction jika gagal
