# Automated Sound Effect Syncing Guide
Stop wasting hours hunting through folders. Sync CC0 audio straight onto your timeline automatically.

## What You Need
*   **Openverse API:** Free access to millions of openly licensed audio files. (Check current rate limits on the official Openverse developer docs).
*   **Hyperframes:** A web-tech video editor built for AI projects. (Check their site for current free tier or access options).
*   **Basic Automation Tool:** (Like Make.com or a simple script) to connect the API to your editor.

## Step-by-Step Build

1. **Connect to Openverse**
   * Go to the Openverse developer portal and request your free API credentials (Client ID and Client Secret). 

2. **Set Your Search Query**
   * Use this endpoint to search for audio:
     `https://api.openverse.engineering/v1/audio/`
   * Add a license filter to grab only public domain work: 
     `license=cc0`

3. **Download the Audio File**
   * Pull the direct download URL from the API response JSON.
   * Save the `.mp3` or `.wav` file to your temporary project folder.

4. **Push to Hyperframes**
   * Send the downloaded audio file and your target timestamp data to Hyperframes using its web-tech API or project structure.
   * Example placement payload:
     ```json
     {
       "asset_type": "audio",
       "url": "YOUR_DOWNLOADED_FILE_URL",
       "timeline_start_frame": 150
     }
     ```

5. **Render Your Video**
   * Run your Hyperframes render. 
   * Your sound effects drop onto the exact timeline frames automatically.

## Common Mistakes & Fixes
* **Mistake:** Audio drops in at the wrong second.
  * **Fix:** Double-check your frame rate settings (e.g., 24fps vs 30fps) in Hyperframes so your timeline math matches your video export.
* **Mistake:** API returns a 403 Forbidden error.
  * **Fix:** Make sure you included your proper OAuth2 Bearer token in the Openverse API request header.

Want more practical builds like this? Follow @letagentswork.