---
title: FreeClip
emoji: ✂️
sdk: docker
app_port: 7860
---
# FreeClip

Open-source video clipper. Upload a video or paste a supported public video URL,
choose start/end, then download an MP4. No account or watermark.

## Run locally
Install Python 3.12+, FFmpeg, and dependencies:
```bash
pip install -r requirements.txt
python app.py
```
Open http://127.0.0.1:7860

## Deploy
Use a Docker-capable host (for example Hugging Face Spaces with Docker SDK).
The service needs FFmpeg and outbound internet access for link clipping.
Free hosting tiers may sleep, limit processing time, storage, or bandwidth.

Only process videos you own or have permission to use, and follow each platform's terms.
