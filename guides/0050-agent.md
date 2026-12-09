# Upgrade Your Video Stack: Free Local AI UGC Guide

**Promise:** Build a high-converting UGC ad pipeline on your own machine for the cost of API usage only.

## What You Need
*   **Hardware:** A computer capable of running local AI models (check the `requirements.txt` in the repo for specific GPU/RAM specs).
*   **Software:** Git, Python 3.9+.
*   **Accounts:**
    *   GitHub (free).
    *   API providers for audio (e.g., ElevenLabs) and video rendering (e.g., Runway, Pika, or your preferred local renderer).
*   **Cost:**
    *   **Machina UGC Studio:** $0 (Open Source).
    *   **API Keys:** Pay-per-use (varies by provider). No monthly subscription fees for the studio itself.

## Step-by-Step Setup

1.  **Clone the Repository**
    Open your terminal (Command Prompt or Terminal) and run:
    ```bash
    git clone https://github.com/machina-exm/machinas-ugc-studio.git
    cd machinas-ugc-studio
    ```

2.  **Install Dependencies**
    Create a virtual environment and install required packages:
    ```bash
    python -m venv venv
    # Windows:
    venv\Scripts\activate
    # Mac/Linux:
    source venv/bin/activate

    pip install -r requirements.txt
    ```

3.  **Configure API Keys**
    *   Create a `.env` file in the project root.
    *   Add your API keys for voice and rendering services. Example structure:
        ```env
        VOICE_API_KEY=your_key_here
        RENDER_API_KEY=your_key_here
        ```
    *   *Note:* Check the repo’s `README.md` for the exact variable names required by the current version.

4.  **Run Agent 1: Competitor Teardown**
    *   Launch the studio interface (check `README` for the start command, usually `python main.py` or similar).
    *   Select **Agent 1**.
    *   Input: Paste the URL or names of 3-5 top-performing competitors.
    *   Action: The agent analyzes hooks, pacing, and visual styles.
    *   Output: A structured brief on what works in your niche.

5.  **Run Agent 2: Script Generation**
    *   Select **Agent 2**.
    *   Input: Paste your brand voice guidelines (e.g., "friendly, direct, no jargon") and the competitor brief from Step 4.
    *   Action: The agent writes a script tailored to your brand.
    *   Output: A ready-to-record script with visual cues.

6.  **Run Agent 3: Prompt Conversion**
    *   Select **Agent 3**.
    *   Input: Upload reference images or describe the visual style.
    *   Action: The agent converts these references into optimized prompts for your video generation model.
    *   Output: Clean, copy-paste prompts for your renderer.

7.  **Generate Video Assets**
    *   Use the prompts from Step 6 in your chosen video generation tool (local or API-based).
    *   Generate voiceover using your configured voice API.

8.  **Run Agent 4: Montage & Stitching**
    *   Select **Agent 4**.
    *   Input: Upload your generated video clips and audio files.
    *   Action: The agent arranges clips on the timeline, syncs audio, and stitches transitions.
    *   Output: Final video file.

## Common Mistakes & Fixes

*   **Mistake:** "Model not found" or "Module error."
    *   **Fix:** Ensure you activated the virtual environment (`venv`) before running commands. Re-run `pip install -r requirements.txt`.
*   **Mistake:** Low-quality video output.
    *   **Fix:** Agent 3 generates prompts, but quality depends on your rendering engine. Use a high-resolution model for rendering. Check that your API key has sufficient credits.
*   **Mistake:** Audio out of sync.
    *   **Fix:** In Agent 4, use the "Auto-Sync" feature. If manual, trim silence from the start of audio files before uploading.
*   **Mistake:** Repo structure changed.
    *   **Fix:** Always read the `README.md` inside the downloaded folder. Open-source projects update frequently. If steps don’t match, check the latest commit messages.

## Next Step
Follow **@letagentswork** for more practical AI automation guides.