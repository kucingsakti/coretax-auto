# CoreTax Captcha Setup Guide

Complete guide untuk setup captcha solver untuk CoreTax dengan 6-digit numeric captchas.

## 📋 Spesifikasi CoreTax Captcha

- **Ukuran**: 150x40 pixels
- **Panjang**: 6 karakter
- **Charset**: `1234567890` (angka saja)
- **Style**: Government-style dengan background terang

## 🚀 Quick Start (3 Steps)

### Option A: Automatic Workflow

Jalankan semua steps sekaligus:

```bash
coretax_workflow.bat
```

### Option B: Manual Step-by-Step

Jalankan satu per satu untuk kontrol lebih baik:

#### Step 1: Generate Dataset
```bash
1_generate_coretax.bat
```

Atau manual:
```bash
python generate_coretax_dataset.py --count 2000 --output ./data/coretax_dataset
```

**Output**: 2000 captcha images di `./data/coretax_dataset/`

---

#### Step 2: Train Model
```bash
2_train_coretax.bat
```

Atau manual:
```bash
python train_captcha_model.py \
  --data_dir ./data/coretax_dataset \
  --output ./models/coretax_model.h5 \
  --input_width 150 \
  --input_height 40 \
  --max_length 6 \
  --charset "1234567890" \
  --epochs 50
```

**Duration**: 10-30 menit tergantung hardware
**Output**: Model file `./models/coretax_model.h5`

---

#### Step 3: Test Model
```bash
3_test_coretax.bat
```

Atau manual:
```bash
python test_captcha_model.py \
  --model ./models/coretax_model.h5 \
  --dataset ./data/coretax_dataset \
  --count 20 \
  --width 150 \
  --height 40 \
  --max_length 6 \
  --charset "1234567890"
```

**Expected**: Accuracy 70%+ untuk model yang baik

---

## ⚙️ Configuration

Setelah model trained dan tested, update `config/settings.yaml`:

```yaml
captcha:
  enabled: true
  default_strategy: "deep_learning"  # Change from "ocr" to "deep_learning"
  
  deep_learning:
    model_path: "./models/coretax_model.h5"
    input_width: 150
    input_height: 40
    max_text_length: 6
    charset: "1234567890"
  
  min_confidence: 0.7
  save_failed_captchas: true
  failed_captcha_dir: "./temp/captcha"
```

## 📊 Parameter Reference

### Generate Dataset

| Parameter | Value | Description |
|-----------|-------|-------------|
| `--count` | 2000+ | Jumlah images (5000+ untuk production) |
| `--output` | `./data/coretax_dataset` | Output directory |
| `--width` | 150 | Image width |
| `--height` | 40 | Image height |
| `--length` | 6 | Captcha length |
| `--charset` | `1234567890` | Character set |
| `--font_size` | 28 | Font size |

### Train Model

| Parameter | Value | Description |
|-----------|-------|-------------|
| `--data_dir` | `./data/coretax_dataset` | Dataset directory |
| `--output` | `./models/coretax_model.h5` | Model output path |
| `--input_width` | 150 | Model input width |
| `--input_height` | 40 | Model input height |
| `--max_length` | 6 | Max text length |
| `--charset` | `1234567890` | Character set |
| `--epochs` | 50 | Training epochs |
| `--batch_size` | 32 | Batch size |

### Test Model

| Parameter | Value | Description |
|-----------|-------|-------------|
| `--model` | `./models/coretax_model.h5` | Model path |
| `--dataset` | `./data/coretax_dataset` | Test dataset |
| `--count` | 20 | Number of test images |
| `--width` | 150 | Model input width |
| `--height` | 40 | Model input height |
| `--max_length` | 6 | Max text length |
| `--charset` | `1234567890` | Character set |

## 🔧 Advanced Usage

### Generate More Data

Untuk production, generate lebih banyak data:

```bash
python generate_coretax_dataset.py --count 5000 --output ./data/coretax_production
```

### Train with More Epochs

Untuk accuracy lebih tinggi:

```bash
python train_captcha_model.py \
  --data_dir ./data/coretax_dataset \
  --output ./models/coretax_model.h5 \
  --input_width 150 \
  --input_height 40 \
  --max_length 6 \
  --charset "1234567890" \
  --epochs 100
```

### Test with Real Captchas

Setelah collect failed captchas di `./temp/captcha/`:

```bash
python test_captcha_model.py \
  --model ./models/coretax_model.h5 \
  --real \
  --width 150 \
  --height 40 \
  --max_length 6 \
  --charset "1234567890"
```

### Test Single Image

```bash
python test_captcha_model.py \
  --model ./models/coretax_model.h5 \
  --image ./path/to/captcha.png \
  --width 150 \
  --height 40 \
  --max_length 6 \
  --charset "1234567890"
```

## 📁 File Structure

```
coretax-auto/
├── 1_generate_coretax.bat          # Step 1: Generate dataset
├── 2_train_coretax.bat             # Step 2: Train model
├── 3_test_coretax.bat              # Step 3: Test model
├── coretax_workflow.bat            # Complete workflow
├── generate_coretax_dataset.py     # Dataset generator
├── train_captcha_model.py          # Model trainer
├── test_captcha_model.py           # Model tester
├── data/
│   └── coretax_dataset/            # Generated dataset
│       ├── 123456.png
│       ├── 789012.png
│       └── ...
├── models/
│   └── coretax_model.h5            # Trained model
└── temp/
    └── captcha/                    # Failed captchas (for retraining)
```

## 🎯 Expected Results

### Dataset Generation
- **Time**: ~1 second per 10 images
- **Output**: 2000 PNG files (10-17KB each)
- **Total size**: ~25-35 MB

### Model Training
- **Time**: 10-30 minutes (depends on hardware)
- **Epochs**: 50 (can increase for better accuracy)
- **Expected accuracy**: 90%+ on training data

### Model Testing
- **Synthetic data**: 70-95% accuracy
- **Real data**: 60-80% accuracy (varies by captcha difficulty)

## 🐛 Troubleshooting

### Issue: Low Accuracy (<50%)

**Solutions:**
1. Generate more data (5000+ images)
2. Train with more epochs (100+)
3. Check if dataset images look like real CoreTax captchas
4. Retrain with real failed captchas mixed in

### Issue: Model Size Mismatch

**Error**: `expected shape=(None, 50, 200, 1), found shape=(1, 40, 150)`

**Solution**: Ensure all parameters match:
- Generate: `--width 150 --height 40`
- Train: `--input_width 150 --input_height 40`
- Test: `--width 150 --height 40`

### Issue: Charset Mismatch

**Error**: Model predicts letters but captcha is numbers only

**Solution**: Ensure charset is consistent:
- Generate: `--charset "1234567890"`
- Train: `--charset "1234567890"`
- Test: `--charset "1234567890"`
- Config: `charset: "1234567890"`

## 💡 Tips

1. **Start small**: Test with 100 images first
2. **Review samples**: Check `./data/coretax_dataset/` to ensure quality
3. **Iterative improvement**: Retrain with real failed captchas
4. **Monitor performance**: Check `./temp/captcha/` for failures
5. **Backup models**: Keep old models before retraining

## 📚 Related Documentation

- **TRAIN_MODEL.md**: Detailed training guide
- **CAPTCHA_SOLVER.md**: Captcha solver architecture
- **CORETAX_DATASET_GUIDE.md**: Dataset generation guide

---

**Status**: ✅ Ready to use
**Last Updated**: 2025-12-03
**Optimized for**: CoreTax 6-digit numeric captchas
