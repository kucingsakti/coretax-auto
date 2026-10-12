# CoreTax Captcha Dataset Generator - Quick Guide

## ✅ Test Results

Generator berhasil ditest dan menghasilkan captcha dengan karakteristik CoreTax:

- ✅ **Dimensions**: 150x40 pixels (government size)
- ✅ **Length**: 5 characters
- ✅ **Charset**: `23456789ABCDEFGHJKLMNPQRSTUVWXYZ` (no confusing chars)
- ✅ **Font**: Government-style (Arial/Calibri/Tahoma)
- ✅ **Style**: Light backgrounds, minimal noise, government colors

## 🚀 Quick Start

### Generate Test Dataset (10 images)
```bash
python generate_coretax_dataset.py --count 10 --output ./data/test_coretax
```

### Generate Sample Dataset (100 images)
```bash
python generate_coretax_dataset.py --count 100 --output ./data/coretax_sample
```

### Generate Production Dataset (5000+ images)
```bash
python generate_coretax_dataset.py --count 5000 --output ./data/coretax_production
```

## 📊 Generated Files

Example output:
```
data/coretax_sample/
    2QUHV.png  (17KB)
    2UBCQ.png  (12KB)
    3U3KB.png  (11KB)
    46299.png  (16KB)
    ...
```

## 🎓 Training Workflow

### 1. Generate Dataset
```bash
python generate_coretax_dataset.py --count 5000
```

### 2. Train Model
```bash
python train_captcha_model.py \
  --data_dir ./data/coretax_dataset \
  --output ./models/coretax_model.h5 \
  --input_width 150 \
  --input_height 40 \
  --max_length 5 \
  --charset "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
```

### 3. Update Config
Edit `config/settings.yaml`:
```yaml
captcha:
  default_strategy: "deep_learning"
  deep_learning:
    model_path: "./models/coretax_model.h5"
    input_width: 150
    input_height: 40
    max_text_length: 5
    charset: "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
```

### 4. Test
```bash
python main.py
```

## 🎨 CoreTax-Style Features

| Feature | Value | Reason |
|---------|-------|--------|
| **Size** | 150x40 | Government sites use smaller captchas |
| **Length** | 5 chars | Indonesian gov typically 4-6 chars |
| **Charset** | No 0,1,I,O | Avoid confusing characters |
| **Background** | White/Light gray | Government style |
| **Colors** | Navy, dark red, black | Official colors |
| **Noise** | Light | Government captchas are cleaner |
| **Lines** | Horizontal/diagonal | Government pattern |
| **Font** | Arial/Calibri/Tahoma | Government fonts |
| **Rotation** | Slight (±15°) | Common in secure captchas |
| **Grid** | Optional subtle grid | Secure government style |

## 💡 Tips

1. **Start small**: Test with 100 images first
2. **Review samples**: Check if they look like real CoreTax captchas
3. **Iterate**: Adjust parameters based on real captcha failures
4. **Mix data**: Combine synthetic + real failed captchas for best results
5. **Retrain**: Update model as you collect more real captcha data

## 📁 File Structure

```
coretax-auto/
├── generate_coretax_dataset.py      # Quick generator (this script)
├── generate_captcha_dataset.py      # Main generator (with all options)
├── train_captcha_model.py           # Model trainer
├── data/
│   ├── test_coretax/               # Test dataset (10 images)
│   ├── coretax_sample/             # Sample dataset (100 images)
│   └── coretax_dataset/            # Production dataset (2000+ images)
└── models/
    └── coretax_model.h5            # Trained model
```

## 🔧 Advanced Usage

### Custom Parameters
```bash
python generate_captcha_dataset.py \
  --output ./data/custom \
  --count 1000 \
  --width 150 \
  --height 40 \
  --length 5 \
  --charset "23456789ABCDEFGHJKLMNPQRSTUVWXYZ" \
  --font_size 28
```

### Different Government Sites
```bash
# For sites with 6-character captchas
python generate_captcha_dataset.py --length 6 --count 2000

# For sites with different charset
python generate_captcha_dataset.py --charset "ABCDEFGHIJKLMNOPQRSTUVWXYZ" --count 2000
```

## ✅ Verification

Check generated captchas:
1. Open `data/coretax_sample/` folder
2. View random images
3. Verify they look like government captchas:
   - Clean appearance
   - Light background
   - Readable text
   - Minimal interference
   - Government-style colors

## 📚 Documentation

- **Full guide**: `docs/TRAIN_MODEL.md`
- **Captcha solver**: `docs/CAPTCHA_SOLVER.md`
- **Troubleshooting**: `docs/TROUBLESHOOTING_CHROME.md`

---

**Status**: ✅ Tested and working (2025-12-03)
**Generated**: 110 test images successfully
**Performance**: ~1 second per 10 images
