# Realistic CoreTax Captcha Solver - Complete Guide

## 🎯 Overview

Generator ini dibuat berdasarkan analisis **real CoreTax captchas** untuk menghasilkan dataset training yang sangat mirip dengan captcha asli.

## 📊 Real CoreTax Captcha Characteristics

Berdasarkan analisis captcha asli dari CoreTax:

| Feature | Description |
|---------|-------------|
| **Background** | Complex gradient (not solid white) |
| **Pattern** | Diagonal lines and shapes overlay |
| **Interference** | 15-25 crossing lines (HEAVY) |
| **Noise** | Significant salt & pepper noise |
| **Font** | Bold, black text |
| **Distortion** | Slight character variation |
| **Size** | 150x40 pixels |
| **Length** | 6 digits |
| **Charset** | 1234567890 (numbers only) |

## 🚀 Quick Start

### Step 1: Generate Realistic Dataset
```bash
1_generate_realistic.bat
```

**What it does:**
- Generates 3000 realistic captchas
- Complex gradient backgrounds
- Heavy interference (15-25 lines per image)
- Significant noise
- Bold fonts with distortion

**Time**: ~30 seconds

---

### Step 2: Train Model
```bash
2_train_realistic.bat
```

**What it does:**
- Trains with 100 epochs (more than basic)
- Optimized for complex captchas
- Uses realistic dataset

**Time**: 20-60 minutes (depends on hardware)

---

### Step 3: Test Model
```bash
3_test_realistic.bat
```

**What it does:**
- Tests with 30 synthetic captchas
- Tests with REAL CoreTax captchas from `temp/captcha/`
- Shows accuracy for both

**Time**: ~2 minutes

---

## 📝 Manual Commands

### Generate Realistic Dataset
```bash
python generate_coretax_realistic.py --count 3000 --output ./data/coretax_realistic
```

### Train with Realistic Dataset
```bash
python train_captcha_model.py \
  --data_dir ./data/coretax_realistic \
  --output ./models/coretax_realistic.h5 \
  --input_width 150 \
  --input_height 40 \
  --max_length 6 \
  --charset "1234567890" \
  --epochs 100 \
  --batch_size 32
```

### Test Model
```bash
# Test with synthetic
python test_captcha_model.py \
  --model ./models/coretax_realistic.h5 \
  --dataset ./data/coretax_realistic \
  --count 30 \
  --width 150 --height 40 \
  --max_length 6 --charset "1234567890"

# Test with real captchas
python test_captcha_model.py \
  --model ./models/coretax_realistic.h5 \
  --real \
  --width 150 --height 40 \
  --max_length 6 --charset "1234567890"
```

## 🎨 Generator Features

### 1. Complex Background
- Gradient from light to lighter gray
- Random noise in gradient
- Not solid white (matches real CoreTax)

### 2. Background Pattern
- Diagonal line patterns
- Random ellipse shapes
- Semi-transparent overlay

### 3. Heavy Interference Lines
- **15-25 lines per image** (real CoreTax has many!)
- Random positions and angles
- Gray tones (100-180)
- Variable width (1-2 pixels)

### 4. Text Rendering
- **Bold fonts** (Arial Bold preferred)
- Black text (0-40 gray value)
- Character-by-character variation
- Slight vertical offset per character

### 5. Noise
- Salt & pepper noise
- 12-15% noise level
- Applied to all RGB channels

### 6. Post-processing
- Gaussian blur (0.5 radius)
- Makes it look more realistic

## 📊 Expected Results

### Dataset Generation
- **Time**: ~30 seconds for 3000 images
- **Size**: ~40-50 MB total
- **Quality**: Very similar to real CoreTax

### Model Training
- **Time**: 20-60 minutes
- **Epochs**: 100
- **Expected training accuracy**: 85-95%

### Model Testing
- **Synthetic data**: 70-90% accuracy
- **Real CoreTax data**: 50-70% accuracy (realistic expectation)

## 🔧 Advanced Tuning

### If Accuracy is Low (<50% on real captchas)

#### Option 1: Generate More Data
```bash
python generate_coretax_realistic.py --count 5000 --output ./data/coretax_large
```

#### Option 2: Train Longer
```bash
python train_captcha_model.py \
  --data_dir ./data/coretax_realistic \
  --output ./models/coretax_v2.h5 \
  --input_width 150 --input_height 40 \
  --max_length 6 --charset "1234567890" \
  --epochs 150
```

#### Option 3: Mix Real Failed Captchas

1. Collect failed captchas in `temp/captcha/`
2. Manually label them (rename to correct text)
3. Copy to dataset folder
4. Retrain

```bash
# Copy real captchas to dataset
copy temp\captcha\*.png data\coretax_realistic\

# Retrain
python train_captcha_model.py \
  --data_dir ./data/coretax_realistic \
  --output ./models/coretax_mixed.h5 \
  --input_width 150 --input_height 40 \
  --max_length 6 --charset "1234567890" \
  --epochs 100
```

## ⚙️ Configuration

After training, update `config/settings.yaml`:

```yaml
captcha:
  enabled: true
  default_strategy: "deep_learning"
  
  deep_learning:
    model_path: "./models/coretax_realistic.h5"
    input_width: 150
    input_height: 40
    max_text_length: 6
    charset: "1234567890"
  
  min_confidence: 0.6  # Lower for realistic captchas
  save_failed_captchas: true
  failed_captcha_dir: "./temp/captcha"
```

## 📁 File Structure

```
coretax-auto/
├── generate_coretax_realistic.py   # Realistic generator
├── 1_generate_realistic.bat        # Step 1
├── 2_train_realistic.bat           # Step 2
├── 3_test_realistic.bat            # Step 3
├── data/
│   ├── coretax_realistic/          # Realistic dataset (3000 images)
│   └── test_realistic/             # Test samples
├── models/
│   └── coretax_realistic.h5        # Trained model
└── temp/
    └── captcha/                    # Real failed captchas
```

## 🎯 Key Differences from Basic Generator

| Feature | Basic Generator | Realistic Generator |
|---------|----------------|---------------------|
| Background | Solid white/light gray | Complex gradient |
| Pattern | None | Diagonal lines + shapes |
| Interference | 2-4 lines | 15-25 lines |
| Noise | Light (5-8%) | Heavy (12-15%) |
| Font | Regular | Bold |
| Blur | Optional | Always applied |
| Realism | Low | High |

## 💡 Tips for Best Results

1. **Review Samples**: Always check generated images match real CoreTax
2. **Start with 3000**: Good balance between time and accuracy
3. **Train with 100 epochs**: Complex captchas need more training
4. **Test with real data**: Synthetic accuracy doesn't guarantee real accuracy
5. **Iterate**: Collect failed captchas and retrain periodically
6. **Monitor performance**: Check `temp/captcha/` for failures
7. **Adjust confidence**: Lower `min_confidence` if too many false negatives

## 🐛 Troubleshooting

### Generated captchas don't look like real ones

**Solution**: Adjust parameters in `generate_coretax_realistic.py`:
- Increase `num_lines` in `add_heavy_interference_lines()`
- Increase `noise_level` in `add_heavy_noise()`
- Adjust gradient in `create_complex_background()`

### Model accuracy is low on real captchas

**Solutions**:
1. Generate more data (5000+)
2. Train longer (150-200 epochs)
3. Mix in real failed captchas
4. Adjust preprocessing in model

### Training is too slow

**Solutions**:
1. Reduce dataset size (2000 images)
2. Reduce epochs (50-75)
3. Use GPU if available
4. Reduce batch size

## 📚 Related Files

- **generate_coretax_realistic.py** - Main realistic generator
- **test_captcha_model.py** - Model tester
- **train_captcha_model.py** - Model trainer
- **CORETAX_SETUP.md** - Basic setup guide

---

**Status**: ✅ Optimized for real CoreTax captchas
**Last Updated**: 2025-12-03
**Recommended for**: Production use with real CoreTax
