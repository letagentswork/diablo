# Build Your Free Local Voice Lab
Clone your voice locally and cancel your monthly subscriptions for good.

## What You Need
*   **A Computer:** Mac, Windows, or Linux with a microphone.
*   **Git:** Free tool to download code. (Check git-scm.com)
*   **Python:** Free programming language (Version 3.10 or 3.11 recommended). (Check python.org)
*   **Open-Source Repo:** We use standard open-source TTS models like Coqui XTTS.
*   **Total Cost:** $0.

---

## Step-by-Step Setup Guide

### Step 1: Install Python and Git
If you don't have them yet, download and install Git and Python on your machine. Make sure to check the box that says "Add Python to PATH" during the Windows installation.

### Step 2: Clone the Repository
Open your terminal (Mac) or Command Prompt/PowerShell (Windows). Run this command to download the voice lab files:
```bash
git clone https://github.com/coqui-ai/TTS.git
```
Then, move into the new folder:
```bash
cd TTS
```

### Step 3: Install Dependencies
Install the required tools so the program can run on your computer. Run this command in your terminal:
```bash
pip install -e .
```
*(Note: This might take a few minutes depending on your internet speed.)*

### Step 4: Record Your Voice Sample
Record a clean, 60-second audio clip of your voice speaking clearly in a quiet room. 
*   Save the file as a `.wav` format.
*   Drop this audio file directly into your project's training or target folder.

### Step 5: Run the Inference Script
Generate your custom audio. Run the text-to-speech command in your terminal, pointing it to your new voice file:
```bash
tts --text "Type what you want your voice to say right here." --model_name tts_models/multilingual/multi-dataset/xtts_v2 --speaker_wav "path/to/your-audio.wav" --language_idx en
```
Your computer will process the audio locally. Your recurring software cost is now zero dollars.

---

## Common Mistakes & Fixes

*   **Error: "Python is not recognized as a command"**
    *   *Fix:* Python isn't added to your system PATH. Reinstall Python and check the "Add to PATH" box.
*   **Generated voice sounds robotic or choppy**
    *   *Fix:* Your input audio sample had background noise. Record a new 60-second sample in a quiet room with a decent microphone.
*   **Out of memory errors**
    *   *Fix:* Running local AI takes hardware power. Close heavy applications like video editors or games while running the inference script.

---

Want more practical AI builds that save you money? Follow **@letagentswork**.