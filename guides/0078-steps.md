# Build Your Own Voice Clone for Free  
Run a private, unlimited voice model on your own machine — no subscriptions, no cloud, no data leaving your computer.

---

## What You Need

| Tool | Purpose | Cost | Where to Get |
|------|---------|------|--------------|
| **Python 3.10+** | Runtime for all tools | Free | [python.org](https://www.python.org/downloads/) |
| **Git** | Clone repositories | Free | [git-scm.com](https://git-scm.com/) |
| **FFmpeg** | Audio cleaning & conversion | Free | [ffmpeg.org](https://ffmpeg.org/download.html) or `winget install ffmpeg` / `brew install ffmpeg` / `sudo apt install ffmpeg` |
| **Whisper (OpenAI)** | Speech-to-text for transcripts | Free (local) | `pip install openai-whisper` |
| **Coqui TTS (XTTS v2)** | Voice cloning & synthesis | Free (open-source) | `pip install coqui-tts` |
| **NVIDIA GPU (8 GB+ VRAM)** | *Recommended* for speed | You already have it or $0 | Check: `nvidia-smi` |
| **CPU fallback** | Works without GPU, slower | $0 | Any modern laptop/desktop |
| **1–2 min clean audio** | Your voice sample (WAV, 16 kHz, mono) | $0 | Record in Audacity / phone / OBS |

**Total software cost: $0.**  
**Hardware cost: $0 if you already own a compatible machine.**  
**Electricity: pennies per hour.**

> ⚠️ Coqui.ai (the company) shut down in 2024. The open-source `coqui-tts` library and XTTS v2 model weights remain on GitHub and Hugging Face. They are community-maintained. Verify current status: [github.com/coqui-ai/TTS](https://github.com/coqui-ai/TTS)

---

## Step-by-Step Guide (Non-Coder Friendly)

### 1. Set Up a Clean Workspace
```bash
mkdir voice-clone && cd voice-clone
python -m venv venv
# Windows:
venv\Scripts\activate
# macOS/Linux:
source venv/bin/activate
```

### 2. Install Core Tools
```bash
pip install --upgrade pip
pip install openai-whisper coqui-tts torch torchaudio --index-url https://download.pytorch.org/whl/cu121
# If no NVIDIA GPU, drop `--index-url ...` and use CPU-only PyTorch:
# pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
```

### 3. Prepare Your Voice Sample
- Record 60–120 seconds of **clear, natural speech** (no music, no reverb).
- Save as `my_voice.wav` (16 kHz, mono, 16-bit PCM).
- Convert if needed:
```bash
ffmpeg -i input.m4a -ar 16000 -ac 1 -c:a pcm_s16le my_voice.wav
```

### 4. Generate Transcript with Whisper
```bash
whisper my_voice.wav --model base --language en --output_format txt
```
- Output: `my_voice.txt` — copy the text inside. You’ll need it for training.

### 5. Clone the Voice (XTTS v2 Fine-Tune)
```bash
tts --text "This is a test of my cloned voice." \
    --model_name tts_models/multilingual/multi-dataset/xtts_v2 \
    --speaker_wav my_voice.wav \
    --language en \
    --out_path output.wav
```
- First run downloads ~1.5 GB model weights. Wait.
- `output.wav` = your first clone.

### 6. (Optional) Fine-Tune for Better Quality
> Requires 8 GB+ VRAM. Skip if on CPU — base XTTS v2 already works well.

```bash
# Create training manifest
echo '{"audio_filepath": "my_voice.wav", "text": "PASTE_TRANSCRIPT_HERE", "speaker_name": "me"}' > train.jsonl

# Fine-tune (takes 10–30 min on RTX 3080)
python -m TTS.bin.train_xtts \
    --model_name tts_models/multilingual/multi-dataset/xtts_v2 \
    --train_csv train.jsonl \
    --output_path ./my_xtts \
    --epochs 3 \
    --batch_size 2 \
    --grad_accum 4
```
- Use your fine-tuned model:
```bash
tts --text "Hello from my fine-tuned clone." \
    --model_path ./my_xtts/best_model.pth \
    --config_path ./my_xtts/config.json \
    --speaker_wav my_voice.wav \
    --language en \
    --out_path fine_tuned.wav
```

### 7. Use It Anywhere
- Drop `output.wav` or `fine_tuned.wav` into your editor (DaVinci, Premiere, Audacity, CapCut).
- Automate with a script:
```bash
# generate.py
from TTS.api import TTS
tts = TTS("tts_models/multilingual/multi-dataset/xtts_v2", gpu=True)
tts.tts_to_file(text="Your script here.", speaker_wav="my_voice.wav", language="en", file_path="line.wav")
```
Run: `python generate.py`

---

## Common Mistakes & Fixes

| Symptom | Cause | Fix |
|--------|-------|-----|
| `ModuleNotFoundError: TTS` | Wrong env or install failed | Re-run `pip install coqui-tts` inside active venv |
| `CUDA out of memory` | GPU VRAM full | Use `--batch_size 1`, close browser, or run on CPU |
| Clone sounds robotic / muffled | Noisy or short sample | Re-record: 2 min, quiet room, pop filter, 16 kHz mono WAV |
| Whisper transcript is wrong | Accent / background noise | Use `--model medium` or `--model large` (slower, better) |
| `ffmpeg: command not found` | Not in PATH | Reinstall FFmpeg, restart terminal, verify `ffmpeg -version` |
| Model download fails | Network / Hugging Face rate limit | Set `HF_HUB_OFFLINE=0`, retry, or use VPN |
| Fine-tune crashes at epoch 1 | VRAM < 8 GB | Reduce `batch_size` to 1, increase `grad_accum` to 8 |
| Output has weird artifacts | Sample rate mismatch | Ensure `my_voice.wav` is exactly 16000 Hz mono |

> Not sure if your GPU works? Run: `python -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU only')"`

---

## Next Step
Follow **@letagentswork** for more local-AI builds that save money and keep your data yours.