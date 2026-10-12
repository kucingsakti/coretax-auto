# CoreTax Auto - Organized Project Structure

Aplikasi otomasi untuk mengekstrak data dari CoreTax dengan GUI modern.

## 📁 Project Structure

```
coretax-auto/
├── 📂 src/                     # Source code utama
├── 📂 config/                  # File konfigurasi
├── 📂 data/                    # Output data
├── 📂 logs/                    # Log files
├── 📂 build_tools/             # Tools untuk build & packaging
│   ├── executable/             # Build .exe files
│   ├── distribution/           # Build distribusi BAT
│   └── installers/             # Installer tools
├── 📂 releases/                # File release siap distribusi
│   ├── executable/             # Release .exe (deprecated)
│   ├── distribution/           # Release BAT (recommended)
│   └── archives/               # Archive lama
├── 📂 documentation/           # Dokumentasi lengkap
│   ├── build_guides/           # Panduan build
│   ├── user_guides/            # Panduan user
│   └── development/            # Docs development
├── 📂 scripts/                 # Script utilitas
│   ├── testing/                # Testing scripts
│   ├── utilities/              # Utility scripts
│   ├── setup/                  # Setup scripts
│   └── workflow_old/           # Old workflow (deprecated)
├── 📂 temp_files/              # File temporary
│   ├── old_builds/             # Build artifacts lama
│   └── backup/                 # Backup files
├── 📄 main.py                  # Entry point aplikasi
├── 📄 requirements.txt         # Python dependencies
└── 📄 README.md               # File ini
```

## 🚀 Quick Start

### For End Users (Recommended)
1. Download: `releases/distribution/CoreTaxAuto_Distribution_BAT_v1.0.0.zip`
2. Extract dan jalankan `setup.bat` (first time)
3. Jalankan `run.bat` (daily use)

### For Developers
1. Clone repository
2. Install dependencies: `pip install -r requirements.txt`
3. Run: `python main.py`

## 📖 Documentation

- **User Guide**: `documentation/user_guides/README.md`
- **Build Guide**: `documentation/build_guides/PANDUAN_BUILD_EXE.md`
- **API Docs**: `src/docs/README.md`

## 🔧 Development

- **Testing**: `scripts/testing/`
- **Build Tools**: `build_tools/`
- **Utilities**: `scripts/utilities/`

## 📦 Latest Release

**Recommended**: BAT Distribution Version
- File: `releases/distribution/CoreTaxAuto_Distribution_BAT_v1.0.0.zip`
- Type: Pure Python dengan batch files
- Size: ~0.3MB
- Status: ✅ Production Ready, No Recursion Issues

## 🎯 Features

- ✅ Multi-tax support (Pajak Keluaran & Masukan)
- ✅ Automatic captcha solver (OCR + Deep Learning)
- ✅ Multiple export formats (JSON, XLSX, PDF)
- ✅ Proxy support
- ✅ Modern GUI (CustomTkinter)
- ✅ Comprehensive logging

## 🏆 Status

**Current Version**: 1.0.0  
**Status**: ✅ Production Ready  
**Last Updated**: December 13, 2025  

---

*Project organized and ready for production use!*
