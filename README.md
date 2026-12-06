# ClipForge AI — Render free prototype

## Deploy from an Android phone
1. Create a GitHub repository and upload the CONTENTS of this folder (not the ZIP file itself).
2. Open https://render.com and sign in with GitHub.
3. Choose New → Web Service → connect your repository.
4. Render should detect the Dockerfile. Choose the Free instance plan and deploy.
5. Open the generated `*.onrender.com` address.

## Limits
- Free Render web services sleep after 15 minutes without traffic and wake on the next request.
- Local files are ephemeral and may disappear after restart/sleep/redeploy.
- The free service is small (512 MB RAM). Long/high-resolution streams may fail or process slowly.
- This prototype currently makes vertical crops and selects transcript-keyword moments only if Whisper is separately installed. This lightweight free build omits Whisper to reduce memory use, so it will generate evenly spaced review clips, not genuinely AI-selected highlights.
- Twitch VOD downloads can fail for private, subscriber-only, restricted, or otherwise inaccessible videos. Upload a video you have rights to use if necessary.
- Face tracking, animated captions, gameplay overlay, and genuine semantic AI highlight ranking are not implemented yet.
