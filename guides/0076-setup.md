# Local Voice Cloning Guide
Stop paying $22/month for ElevenLabs and run voice cloning locally for free.

## What You Need
* **A Computer:** Mac, Windows, or Linux. (An NVIDIA GPU helps it run fast, but a CPU works too). **Cost: $0.**
* **Git:** To download the code. **Cost: $0.**
* **Python (3.10 or newer):** To run the scripts. **Cost: $0.**
* **An Open-Source Repo:** We use community voice cloning models from GitHub (like Coqui XTTS). **Cost: $0.**

---

## Step-by-Step Build Guide

### Step 1: Install Git and Python
If you don't have them yet, download and install [Git](https://git-scm.com/) and [Python](https://www.python.org/). 
*Check your install by opening your terminal and typing:*
`git --version`
`python --version`

### Step 2: Clone the Repository
Open your terminal (Command Prompt on Windows, Terminal on Mac). Run this command to download the open-source voice cloning project:
```bash
git clone https://github.com/coqui-ai/TTS
```
*(Note: Replace with your preferred active voice cloning repository URL if needed).*

### Step 3: Install Dependencies
Navigate into the new folder and install the required Python packages and PyTorch:
```bash
cd TTS
pip install -r requirements.txt
```
*(Check PyTorch's official site if you need specific GPU acceleration commands for your graphics card).*

### Step 4: Add Your Audio Sample
Record or find a clean, 5-second audio clip of the target voice. 
* Drop this file directly into the `input` folder of your project directory.
* Make sure there is no background noise for the best clone quality.

### Step 5: Run the Inference Script
Generate your custom audio without cloud limits. Run the local generation command in your terminal:
```bash
python inference.py --input_path input/sample.wav --text "Your text goes here."
```
Your computer will process the audio locally. Your generated file will appear in the output folder. Zero monthly bills. Unlimited generation.

---

## Common Mistakes & Fixes

* **"Command not found: pip" or "python"**
  * *Fix:* Reinstall Python and make sure to check the box that says "Add Python to PATH" during setup.
* **Generation is extremely slow**
  * *Fix:* You are likely running on your CPU instead of a GPU. Check your PyTorch installation to ensure it detects your graphics card.
* **Audio output sounds robotic or clipped**
  * *Fix:* Your input sample was too short or had background noise. Use a clean, studio-quality 5-to-10-second WAV file.

---

Want more builds like this? Follow **@letagentswork** for practical AI guides that keep your wallet happy.