# Freefall Setup Guide: Control Your Mac With Your Voice

*Promise: Build your own local voice and screen agent for macOS in 10 minutes, with zero monthly subscription fees.*

## What You Need
- A Mac running macOS.
- Python installed (Free).
- Terminal access (Free).
- An AI model API key (like OpenAI or Anthropic) OR a local model running via Ollama. (Ollama is free; cloud APIs have standard pay-per-use costs).
- The open-source repository: `walidboulanouar/freefall` (Free).

## Step-by-Step Guide

1. **Clone the repository**
   Open your Terminal app and run:
   ```bash
   git clone https://github.com/walidboulanouar/freefall.git
   ```
   Then move into the project folder:
   ```bash
   cd freefall
   ```

2. **Install the dependencies**
   Run this command in your terminal to install the required Python packages:
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure your environment**
   Locate the environment template file, duplicate it, and rename it to `.env`. 
   Open the `.env` file and add your preferred AI model credentials. For example:
   ```env
   MODEL_API_KEY=your_api_key_here
   ```

4. **Grant macOS permissions**
   Open your Mac's **System Settings > Privacy & Security**.
   Enable **Screen Recording** and **Accessibility** access for your Terminal (or your Python application). The agent needs this to see your screen and click elements.

5. **Run the application**
   Launch the app in your terminal:
   ```bash
   python main.py
   ```
   Start speaking your request out loud. The agent will map your screen coordinates and execute the clicks.

## Common Mistakes & Fixes

- **Mistake:** The agent cannot see your screen or fails to click.
  **Fix:** Go back to macOS System Settings. Ensure both Screen Recording and Accessibility permissions are toggled on, then restart your terminal.
- **Mistake:** You get an API authentication error.
  **Fix:** Open your `.env` file and check that your API key was pasted correctly with no extra spaces or missing characters.

## Next Step
Follow @letagentswork for more practical, open-source AI builds that actually work.