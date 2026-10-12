# Install Zstandard for Network Capture

## Problem

CoreTax API menggunakan **Zstandard (zstd)** compression untuk response body. Tanpa library ini, data tidak bisa di-decompress dan akan error:

```
Content-Encoding header: zstd
No compression detected, body is plain
Failed to parse JSON response: Expecting value: line 1 column 1
```

## Solution

Install zstandard library:

```bash
pip install zstandard
```

Atau install semua dependencies:

```bash
pip install -r requirements.txt
```

## Verification

Setelah install, jalankan test:

```python
import zstandard as zstd
print(f"Zstandard version: {zstd.__version__}")
```

Expected output:
```
Zstandard version: 0.23.0
```

## What is Zstandard?

Zstandard (zstd) adalah compression algorithm yang:
- Lebih cepat dari gzip
- Compression ratio lebih baik
- Digunakan oleh Facebook, Netflix, dll
- Semakin populer untuk web APIs

## Magic Bytes

Zstd compressed data dimulai dengan magic bytes:
```
28 b5 2f fd
```

Sistem sekarang otomatis mendeteksi dan decompress zstd response.

## Supported Compressions

Setelah update ini, sistem support:

1. **Zstandard (zstd)** - Magic: `28 b5 2f fd`
2. **Gzip** - Magic: `1f 8b`
3. **Deflate** - Magic: `78 9c`, `78 01`, `78 da`
4. **Brotli** - Header: `Content-Encoding: br`

## Troubleshooting

### Error: "Zstandard not installed"

```bash
pip install zstandard
```

### Error: "No module named 'zstandard'"

Pastikan virtual environment aktif:

```bash
# Windows
venv\Scripts\activate

# Linux/Mac
source venv/bin/activate

# Then install
pip install zstandard
```

### Error: "Failed to decompress zstd"

Kemungkinan:
1. Data corrupt
2. Bukan zstd compression
3. Versi zstandard tidak compatible

Coba reinstall:
```bash
pip uninstall zstandard
pip install zstandard==0.23.0
```

## Alternative: Use HTML Extraction

Jika tidak bisa install zstandard, gunakan HTML extraction (fallback):

```python
# Set browser_controller = None
action = GetDataAction(
    tax_type=TaxType.PAJAK_KELUARAN,
    driver=driver,
    output_format="json",
    browser_controller=None  # Force HTML extraction
)
```

HTML extraction tidak perlu decompress response karena langsung parse dari DOM.
