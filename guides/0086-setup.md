# Run Offline AI on a Raspberry Pi: Save $1200 a Year with This Simple Setup
Get a free, step-by-step guide to running a local AI knowledge base on a Raspberry Pi.

## What You Need
- Raspberry Pi 4 (approx. $55)
- MicroSD card (approx. $10)
- Power supply for Raspberry Pi (approx. $10)
- Internet connection for initial setup (free if you already have it)
- Hugging Face AI models (free)
- Raspberry Pi OS (free)

## Steps to Setup Offline AI
1. **Install Raspberry Pi OS**: Download the Raspberry Pi Imager from the official Raspberry Pi website and install Raspberry Pi OS on your microSD card.
2. **Setup Raspberry Pi**: Insert the microSD card into your Raspberry Pi, connect to a monitor, and follow the on-screen instructions to complete the initial setup.
3. **Install Hugging Face Transformers**: Open the terminal on your Raspberry Pi and run `pip3 install transformers` to install the Hugging Face Transformers library.
4. **Download AI Model**: Run `python -m transformers download-pretrained-model --model-name bert-base-uncased` to download a pre-trained BERT model.
5. **Test AI Model**: Run `python -m transformers test-model --model-name bert-base-uncased` to test the downloaded model.

## Common Mistakes and Fixes
- **Model not downloading**: Check your internet connection and ensure you have enough disk space on your microSD card.
- **Model not working**: Check that you have installed the correct library and downloaded the correct model.

## Next Step
Follow @letagentswork for more tips on using AI to automate your workflow.