# CoreTax Auto - Documentation

Dokumentasi lengkap untuk CoreTax Auto application.

## 📚 Table of Contents

### Getting Started
- [Main README](../README.md) - Overview dan quick start guide
- [QUICKSTART](../QUICKSTART.md) - Panduan cepat memulai

### Installation & Setup
- [INSTALL_TESSERACT.md](INSTALL_TESSERACT.md) - Panduan instalasi Tesseract OCR untuk captcha solver
- [PYTHON_VERSION_FIX.md](PYTHON_VERSION_FIX.md) - Fix untuk Python version compatibility issues

### Features & Usage
- [CAPTCHA_SOLVER.md](CAPTCHA_SOLVER.md) - Panduan lengkap Captcha Solver (strategies, configuration, troubleshooting)
- [TRAIN_MODEL.md](TRAIN_MODEL.md) - Panduan training Deep Learning model untuk captcha recognition

### Troubleshooting
- [TROUBLESHOOTING_CHROME.md](TROUBLESHOOTING_CHROME.md) - Mengatasi masalah Chrome browser dan ChromeDriver
  - Chrome version mismatch
  - Session not created errors
  - Browser launch issues

### Development
- [CONTRIBUTING.md](CONTRIBUTING.md) - Panduan untuk kontributor
- [CHANGELOG](../CHANGELOG.md) - Riwayat perubahan aplikasi

## 🎯 Quick Links

### Captcha Solver
Aplikasi ini dilengkapi dengan automatic captcha solver yang menggunakan dua pendekatan:

1. **OCR Solver** (OpenCV + Tesseract)
   - Untuk captcha sederhana berbasis teks
   - Memerlukan instalasi Tesseract OCR
   - Lihat: [INSTALL_TESSERACT.md](INSTALL_TESSERACT.md)

2. **Deep Learning Solver** (CNN + RNN + CTC)
   - Untuk captcha yang lebih kompleks
   - Menggunakan TensorFlow/Keras
   - Memerlukan trained model

### Browser Automation
Aplikasi menggunakan Selenium dengan Undetected ChromeDriver untuk menghindari deteksi bot.

**Common Issues:**
- Chrome version mismatch → [TROUBLESHOOTING_CHROME.md](TROUBLESHOOTING_CHROME.md)
- Browser tidak launch → Check Chrome installation
- Slow launch → Disable proxy dengan `use_proxy=False`

## 🔧 Configuration

Konfigurasi aplikasi ada di `config/settings.yaml`:

```yaml
# Captcha settings
captcha:
  default_strategy: "auto"  # ocr, deep_learning, atau auto
  captcha_image_id: "dntCaptchaImg"
  captcha_input_id: "DNTCaptchaInputText"
  max_retries: 3
  retry_delay: 2.0

# Browser settings
browser:
  headless: false
  timeout: 30000
  
# Proxy settings
proxy:
  manual: ""  # Set manual proxy jika diperlukan
```

## 🧪 Testing

### Quick Browser Test
```bash
python test_browser_launch.py
```

### Run All Tests
```bash
pytest tests/ -v
```

### Run Property-Based Tests
```bash
pytest tests/captcha/ -v
```

## 📁 Project Structure

```
coretax-auto/
├── src/
│   ├── core/
│   │   ├── browser_controller.py  # Browser automation + captcha integration
│   │   ├── config.py               # Configuration management
│   │   └── proxy_manager.py        # Proxy handling
│   ├── utils/
│   │   ├── captcha_solver.py       # Main captcha solver facade
│   │   └── captcha/
│   │       ├── ocr_solver.py       # OCR-based solver
│   │       ├── dl_solver.py        # Deep Learning solver
│   │       ├── preprocessor.py     # Image preprocessing
│   │       └── model_architecture.py # CNN+RNN+CTC model
│   ├── actions/                    # Automation actions
│   ├── models/                     # Data models
│   └── gui/                        # GUI application
├── tests/
│   └── captcha/                    # Captcha solver tests
├── config/
│   └── settings.yaml               # Main configuration
├── docs/                           # Documentation (you are here!)
├── models/                         # Trained ML models
└── temp/                           # Temporary files

```

## 💡 Tips & Best Practices

### 1. Captcha Solving
- Gunakan strategy "auto" untuk best results
- OCR solver lebih cepat tapi kurang akurat
- DL solver lebih akurat tapi perlu trained model
- Failed captchas disimpan di `temp/captcha/` untuk analysis

### 2. Browser Automation
- Disable headless mode untuk debugging
- Disable proxy untuk testing lebih cepat
- Clear ChromeDriver cache jika ada version issues
- Update Chrome browser secara berkala

### 3. Performance
- Gunakan proxy hanya jika diperlukan
- Set timeout sesuai koneksi internet
- Monitor logs di `logs/` folder

## 🆘 Getting Help

1. **Check Documentation** - Baca docs yang relevan
2. **Check Logs** - Lihat `logs/` folder untuk detail error
3. **Run Tests** - `python test_browser_launch.py`
4. **Clear Cache** - Hapus `temp/` dan `.undetected_chromedriver/`
5. **Create Issue** - Jika masih ada masalah, buat issue dengan:
   - Error message lengkap
   - Log files
   - Python version
   - Chrome version
   - OS information

## 📝 License

This project is for educational and automation purposes.

## 🤝 Contributing

Lihat [CONTRIBUTING.md](CONTRIBUTING.md) untuk panduan kontribusi.

---

**Last Updated:** December 2025
