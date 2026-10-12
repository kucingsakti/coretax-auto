# Font Size Adjustment Guide

## 🎯 Overview

Generator realistic CoreTax sekarang mendukung custom font size untuk menyesuaikan dengan ukuran text pada real CoreTax captcha.

## 📏 Font Size Options

### Default Sizes

| Font Size | Description | Use Case |
|-----------|-------------|----------|
| **32** | Small | Text kecil, banyak space |
| **36** | Medium (default) | Balanced |
| **38** | Large | Recommended for CoreTax |
| **40** | Extra Large | Bold, prominent text |
| **42** | Very Large | Maximum readability |

### Recommended: **38**

Berdasarkan analisis real CoreTax captcha, font size **38** memberikan hasil terbaik:
- Text cukup besar dan bold
- Masih fit dalam 150x40 canvas
- Mirip dengan real CoreTax

## 🚀 Usage

### Option 1: Using Batch File (Updated)

```bash
1_generate_realistic.bat
```

Batch file sudah di-update untuk menggunakan font size **38** secara default.

### Option 2: Manual Command

```bash
# Default (36)
python generate_coretax_realistic.py --count 3000

# Recommended (38)
python generate_coretax_realistic.py --count 3000 --font_size 38

# Large (40)
python generate_coretax_realistic.py --count 3000 --font_size 40

# Extra Large (42)
python generate_coretax_realistic.py --count 3000 --font_size 42
```

### Option 3: Test Different Sizes

Generate samples dengan berbagai ukuran untuk comparison:

```bash
# Small
python generate_coretax_realistic.py --count 10 --output ./data/test_size32 --font_size 32

# Medium
python generate_coretax_realistic.py --count 10 --output ./data/test_size36 --font_size 36

# Large (Recommended)
python generate_coretax_realistic.py --count 10 --output ./data/test_size38 --font_size 38

# Extra Large
python generate_coretax_realistic.py --count 10 --output ./data/test_size40 --font_size 40
```

Kemudian review samples di masing-masing folder dan pilih yang paling mirip dengan real CoreTax.

## 📊 Comparison

### Font Size 32 (Small)
- ✅ Banyak space
- ✅ Clean appearance
- ❌ Text terlalu kecil
- ❌ Kurang bold

### Font Size 36 (Medium - Old Default)
- ✅ Balanced
- ✅ Good readability
- ⚠️ Agak kecil untuk CoreTax
- ⚠️ Kurang prominent

### Font Size 38 (Large - Recommended)
- ✅ **Bold and prominent**
- ✅ **Matches real CoreTax**
- ✅ Good fit in canvas
- ✅ High readability

### Font Size 40 (Extra Large)
- ✅ Very bold
- ✅ Maximum prominence
- ⚠️ Might be too large
- ⚠️ Less space between chars

### Font Size 42 (Very Large)
- ✅ Maximum readability
- ❌ Too large for 150x40
- ❌ Characters might overlap
- ❌ Not recommended

## 🎨 Visual Impact

```
Font Size 32:  9 6 3 1 5 4  (small, lots of space)
Font Size 36:  963154       (medium, balanced)
Font Size 38:  963154       (large, bold) ← RECOMMENDED
Font Size 40:  963154       (extra large, very bold)
Font Size 42:  963154       (too large, cramped)
```

## 💡 Tips

1. **Start with 38**: This is the recommended size based on real CoreTax
2. **Test first**: Generate 10 samples before full dataset
3. **Compare with real**: Put generated captcha next to real CoreTax
4. **Adjust if needed**: If too small, use 40; if too large, use 36
5. **Consistent training**: Use same font size for entire dataset

## 🔧 Advanced: Dynamic Font Size

Jika ingin variasi font size dalam satu dataset (lebih realistic):

Edit `generate_coretax_realistic.py`:

```python
# In the generation loop, add random variation:
font_size = args.font_size + random.randint(-2, 2)  # ±2 variation
image = generate_realistic_coretax_captcha(text, args.width, args.height, font_size)
```

Ini akan menghasilkan captchas dengan slight variation (36-42 jika base adalah 38).

## 📝 Examples

### Generate with Different Sizes

```bash
# Test small
python generate_coretax_realistic.py --count 5 --output ./data/test_small --font_size 32

# Test recommended
python generate_coretax_realistic.py --count 5 --output ./data/test_recommended --font_size 38

# Test large
python generate_coretax_realistic.py --count 5 --output ./data/test_large --font_size 42
```

### Full Dataset with Optimal Size

```bash
# Generate 3000 images with font size 38
python generate_coretax_realistic.py --count 3000 --output ./data/coretax_optimal --font_size 38

# Train
python train_captcha_model.py \
  --data_dir ./data/coretax_optimal \
  --output ./models/coretax_optimal.h5 \
  --input_width 150 --input_height 40 \
  --max_length 6 --charset "1234567890" \
  --epochs 100
```

## 🎯 Recommendation Summary

| Scenario | Font Size | Command |
|----------|-----------|---------|
| **Default (Recommended)** | 38 | `--font_size 38` |
| Text too small | 40 | `--font_size 40` |
| Text too large | 36 | `--font_size 36` |
| Maximum bold | 42 | `--font_size 42` |
| Minimum size | 32 | `--font_size 32` |

## 📚 Related

- **generate_coretax_realistic.py** - Main generator
- **REALISTIC_CORETAX_GUIDE.md** - Complete guide
- **1_generate_realistic.bat** - Updated with font_size 38

---

**Default Font Size**: 36 → **38** (Updated)
**Recommended**: **38** for real CoreTax
**Last Updated**: 2025-12-03
