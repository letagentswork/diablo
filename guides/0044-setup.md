# Free Local Voice Cloning & Dubbing Guide
Stop paying monthly subscription fees for voice AI. Here is how to run top-tier voice cloning locally for zero software cost.

## What You Need
* **Hardware:** A computer with an NVIDIA GPU (recommended for speed) or a recent Mac with Apple Silicon.
* **Python:** Free (version 3.10 or newer). Download from [python.org](https://www.python.org).
* **Git:** Free tool to download code. Download from [git-scm.com](https://git-scm.com).
* **Open-Source Model:** We use projects like Coqui TTS (XTTS) or OpenVoice on GitHub. 
* **Cost:** $0 for software and processing. You only pay for your hardware and electricity.

---

## Step-by-Step Setup

### Step 1: Install Python and Git
1. Install Git and Python on your computer. 
2. Open your terminal (Mac) or Command Prompt / PowerShell (Windows).
3. Type `python --version` to confirm Python is installed correctly.

### Step 2: Download the Open-Source Repository
1. Go to GitHub and search for an active voice cloning repository (such as `Coqui TTS` or `OpenVoice`).
2. Copy the repository URL.
3. In your terminal, type:
   ```bash
   git clone [PASTE_REPOSITORY_URL_HERE]
   cd [REPOSITORY_FOLDER_NAME]
   ```

### Step 3: Install System Dependencies
1. Create a virtual environment to keep your files organized:
   ```bash
   python -m venv venv
   ```
2. Activate the environment:
   * **Windows:** `venv\Scripts\activate`
   * **Mac/Linux:** `source venv/bin/activate`
3. Install the required packages listed in the repository:
   ```bash
   pip install -r requirements.txt
   ```
   *(Note: If you have an NVIDIA GPU, make sure you install the CUDA-enabled version of PyTorch first. Check the specific GitHub README for exact PyTorch commands).*

### Step 4: Prepare Your Audio Sample
1. Record a clean, 6 to 10-second audio sample of the voice you want to clone.
2. Save it as a `.wav` file. 
3. Ensure there is zero background noise, music, or echo in your sample.

### Step 5: Run the Local Script
1. Open the runner script provided in the repository (often named `app.py` or `demo.py`).
2. Launch the local web UI or run the script via terminal command:
   ```bash
   python app.py
   ```
3. Upload your clean `.wav` sample, type or paste your target text, and hit generate. Your custom cloned audio will process locally in minutes.

---

## Common Mistakes and Fixes

* **Error: "CUDA out of memory" or extremely slow processing.**
  * *Fix:* Your computer is trying to run the model on your CPU instead of your GPU. Reinstall PyTorch with the correct CUDA version matching your graphics card.
* **The cloned voice sounds robotic or distorted.**
  * *Fix:* Your input audio sample had background noise or was too short. Record a fresh sample in a quiet room using a decent microphone.
* **Commands failing in the terminal.**
  * *Fix:* Make sure you activated your virtual environment (Step 3) before running `pip install` or running the script.

---

Follow **@letagentswork** for more practical AI workflows that replace expensive software.