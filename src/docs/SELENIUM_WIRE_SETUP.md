# Selenium Wire Setup Guide

## Overview

Network capture menggunakan Selenium Wire untuk menangkap request/response dari browser. Namun, ada beberapa hal yang perlu diperhatikan terkait kompatibilitas dengan undetected_chromedriver.

## Perubahan Implementasi

### Sebelumnya
Browser menggunakan `undetected_chromedriver` dengan parameter `seleniumwire_options`, yang tidak selalu bekerja dengan baik.

### Sekarang
Browser menggunakan `seleniumwire.webdriver.Chrome` secara langsung untuk memastikan network capture bekerja.

## Trade-offs

### Selenium Wire (Network Capture Enabled)
**Kelebihan:**
- ✓ Network capture bekerja
- ✓ Dapat menangkap API response
- ✓ Pagination otomatis dengan data lengkap

**Kekurangan:**
- ✗ Lebih mudah terdeteksi sebagai bot
- ✗ Mungkin perlu bypass CAPTCHA lebih sering

### Undetected ChromeDriver (Stealth Mode)
**Kelebihan:**
- ✓ Lebih sulit terdeteksi sebagai bot
- ✓ Bypass detection lebih baik

**Kekurangan:**
- ✗ Network capture tidak bekerja
- ✗ Harus menggunakan HTML table extraction
- ✗ Pagination manual atau terbatas

## Instalasi

Pastikan Selenium Wire terinstall:

```bash
pip install selenium-wire
```

## Konfigurasi

### Option 1: Gunakan Selenium Wire (Recommended untuk Network Capture)

Ini adalah default behavior sekarang. Browser akan diluncurkan dengan Selenium Wire.

```python
browser = BrowserController()
browser.launch()  # Otomatis menggunakan Selenium Wire

# Cek apakah network tracking tersedia
if browser.is_network_tracking_available():
    print("Network tracking enabled")
else:
    print("Network tracking disabled")
```

### Option 2: Force Fallback ke HTML Extraction

Jika Selenium Wire bermasalah atau ingin menggunakan stealth mode:

```python
# Set browser_controller = None untuk force fallback
action = GetDataAction(
    tax_type=TaxType.PAJAK_KELUARAN,
    driver=driver,
    output_format="json",
    browser_controller=None  # Force HTML extraction
)
```

## Troubleshooting

### Error: "Driver does not have 'requests' attribute"

**Penyebab:** Selenium Wire tidak terinstall atau tidak bekerja

**Solusi:**
```bash
# Reinstall selenium-wire
pip uninstall selenium-wire
pip install selenium-wire

# Atau install versi spesifik
pip install selenium-wire==5.1.0
```

### Error: "Failed to launch with Selenium Wire"

**Penyebab:** Konflik dengan Chrome atau ChromeDriver

**Solusi:**
1. Update Chrome ke versi terbaru
2. Clear ChromeDriver cache:
   ```bash
   # Windows
   rmdir /s /q %USERPROFILE%\.wdm
   
   # Linux/Mac
   rm -rf ~/.wdm
   ```
3. Restart aplikasi

### Browser terdeteksi sebagai bot

**Penyebab:** Selenium Wire menambahkan header yang terdeteksi

**Solusi:**
1. Gunakan proxy
2. Atau gunakan HTML extraction (disable network capture)

## Verifikasi Setup

Jalankan debug script:

```bash
python debug_network.py
```

Output yang benar:
```
✓ Browser launched
✓ Total requests captured: X
✓ Found response for outputinvoice/list
```

Output yang salah:
```
✗ Driver does not have 'requests' attribute
✗ No response found
```

## Fallback Behavior

Sistem memiliki automatic fallback:

1. **Try Network Capture** - Jika browser_controller tersedia dan Selenium Wire bekerja
2. **Fallback to HTML Extraction** - Jika:
   - browser_controller = None
   - Selenium Wire tidak tersedia
   - Network capture gagal
   - Timeout menunggu response

## Best Practices

### Untuk Development/Testing
- Gunakan Selenium Wire untuk network capture
- Lebih cepat dan reliable
- Mudah debug dengan `debug_network.py`

### Untuk Production
- Pertimbangkan trade-off antara stealth vs functionality
- Jika sering kena CAPTCHA, gunakan HTML extraction
- Jika butuh data lengkap dengan pagination, gunakan network capture

## Compatibility Matrix

| Feature | Selenium Wire | Undetected ChromeDriver |
|---------|--------------|------------------------|
| Network Capture | ✓ Yes | ✗ No |
| Stealth Mode | ✗ Limited | ✓ Yes |
| CAPTCHA Bypass | ✗ Harder | ✓ Easier |
| Pagination | ✓ Auto | ~ Manual |
| Data Completeness | ✓ Full | ~ Depends |
| Setup Complexity | ✓ Simple | ~ Complex |

## Migration Guide

### Dari Undetected ChromeDriver ke Selenium Wire

Tidak perlu perubahan kode. Sistem otomatis menggunakan Selenium Wire sekarang.

### Dari Selenium Wire ke Undetected ChromeDriver

Jika ingin kembali ke undetected_chromedriver:

1. Edit `src/core/browser_controller.py`
2. Uncomment fallback code
3. Comment Selenium Wire code
4. Set `browser_controller=None` saat create action

## Support

Jika masih ada masalah:
1. Jalankan `debug_network.py`
2. Cek log file
3. Pastikan Selenium Wire versi terbaru
4. Coba reinstall dependencies
