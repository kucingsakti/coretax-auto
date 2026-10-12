# Troubleshooting Chrome Browser Issues

## Error: "This version of ChromeDriver only supports Chrome version X"

### Penyebab
ChromeDriver yang di-cache tidak cocok dengan versi Chrome browser yang terinstall.

### Solusi

#### Solusi 1: Update Chrome Browser (Recommended)

1. Buka Chrome browser
2. Klik menu (3 titik) → Help → About Google Chrome
3. Chrome akan otomatis update ke versi terbaru
4. Restart Chrome
5. Jalankan aplikasi lagi

#### Solusi 2: Clear ChromeDriver Cache

Jalankan script berikut untuk clear cache:

```python
python -c "import os, shutil; cache_dir = os.path.join(os.path.expanduser('~'), '.undetected_chromedriver'); shutil.rmtree(cache_dir, ignore_errors=True); print('Cache cleared!')"
```

Atau manual:
- Windows: Hapus folder `C:\Users\<YourUsername>\.undetected_chromedriver`
- Linux/Mac: Hapus folder `~/.undetected_chromedriver`

#### Solusi 3: Force Download ChromeDriver

Aplikasi sudah memiliki retry logic yang otomatis clear cache dan download ulang ChromeDriver yang sesuai.

Cukup jalankan aplikasi lagi, dan sistem akan otomatis:
1. Detect versi Chrome Anda
2. Download ChromeDriver yang sesuai
3. Launch browser

### Test Browser Launch

Gunakan test script untuk verify:

```bash
python test_browser_launch.py
```

Script ini akan:
- Launch browser tanpa proxy (lebih cepat)
- Verify captcha methods
- Close browser
- Report hasil

## Error Lainnya

### Error: "Chrome binary not found"

**Penyebab:** Chrome tidak terinstall atau tidak di PATH

**Solusi:**
1. Install Google Chrome dari https://www.google.com/chrome/
2. Atau set path manual di code

### Error: "Session not created"

**Penyebab:** ChromeDriver crash atau tidak compatible

**Solusi:**
1. Clear cache (lihat Solusi 2 di atas)
2. Update Chrome browser
3. Restart komputer

### Error: "DevToolsActivePort file doesn't exist"

**Penyebab:** Chrome gagal start, biasanya karena permission atau antivirus

**Solusi:**
1. Jalankan sebagai Administrator
2. Disable antivirus sementara
3. Tambahkan Chrome ke whitelist antivirus

### Browser Launch Sangat Lambat

**Penyebab:** Proxy checking atau network issues

**Solusi:**
1. Disable proxy: `browser.launch(use_proxy=False)`
2. Check koneksi internet
3. Set timeout lebih tinggi di config

## Tips

### 1. Selalu Update Chrome
Chrome dan ChromeDriver harus compatible. Update Chrome secara berkala.

### 2. Disable Headless untuk Debugging
Jika ada masalah, disable headless mode untuk melihat apa yang terjadi:

```yaml
# config/settings.yaml
browser:
  headless: false
```

### 3. Check Logs
Lihat log di `logs/` folder untuk detail error.

### 4. Test Tanpa Proxy
Untuk testing cepat, disable proxy:

```python
browser.launch(use_proxy=False)
```

## Verifikasi Instalasi

Cek versi Chrome:
```bash
# Windows (PowerShell)
(Get-Item "C:\Program Files\Google\Chrome\Application\chrome.exe").VersionInfo.FileVersion

# Atau buka Chrome → Menu → Help → About Google Chrome
```

Cek undetected-chromedriver:
```bash
python -c "import undetected_chromedriver as uc; print(uc.__version__)"
```

## Kontak Support

Jika masalah masih berlanjut:
1. Check logs di `logs/` folder
2. Capture screenshot error
3. Note versi Chrome dan ChromeDriver
4. Buat issue dengan detail lengkap
