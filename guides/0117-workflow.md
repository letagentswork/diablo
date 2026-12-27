# Build Your Own AI Visual Menu & Inventory Scanner
Get a step-by-step guide to automate your cafe inventory updates from a single photo.

## What You Need
- A Google Cloud account (free tier available)
- A Google Drive account (free)
- A Zapier account (free tier available, $19.99/month for more features)
- A phone with a camera
- Costs: Google Cloud Vision API ($1.50 per 1000 units, with a free $300 credit), Zapier (free tier has limited zaps, paid plans start at $19.99/month)

## Steps to Build Your Pipeline
1. Create a Google Cloud account and enable the Cloud Vision API.
2. Set up a Google Drive folder to store your receipts and create a master spreadsheet.
3. Create a Zapier account and connect your Google Drive and Google Sheets accounts.
4. Set up a new zap with the trigger "New photo in folder" and the action "Create or update spreadsheet row".
5. Configure the Cloud Vision API to read text from images and map it to your spreadsheet.
6. Test your zap with a sample receipt photo and check the updates in your spreadsheet.

## Common Mistakes and Fixes
- Incorrect API credentials: Check your Google Cloud account and API key.
- Zapier zap not triggering: Check your folder settings and zap filters.
- Spreadsheet not updating: Check your spreadsheet settings and API permissions.

## Next Step
Follow @letagentswork for more automation workflows and tips to streamline your small business operations.