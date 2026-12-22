# Brio Internet Archive Add-on

A small HTTP service implementing the Brio/ReChord desktop add-on protocol for
searching Internet Archive audio items and returning direct official file URLs.

## What it does

- Implements `GET /manifest.json`, `GET /search?q=...&quality=...`, and
  `GET /stream/{trackId}?quality=...`.
- Searches Internet Archive audio items.
- Prefers FLAC, WAV, AIFF, and ALAC when the item's metadata lists one.
- Returns the original file URL rather than transcoding audio.
- Enables Brio's download feature (`allowDownloads: 1`).
- Does not bypass access restrictions or DRM.

## Important quality note

Internet Archive metadata is inconsistent. The service labels a file lossless
only when the selected file's extension or format identifies a lossless codec.
It does **not** claim Hi-Res, sample rate, or bit depth unless reliable metadata
is available. The initial version does not currently populate sample rate or
bit depth because those values are not consistently available from the item
metadata.

## Run locally

Requires Python 3.10 or newer.

```bash
python -m pip install -r requirements.txt
uvicorn app:app --host 127.0.0.1 --port 8000
```

Check:

- `http://127.0.0.1:8000/health`
- `http://127.0.0.1:8000/manifest.json`
- `http://127.0.0.1:8000/search?q=Beethoven`

## Add to Brio

Deploy this project to a public Python web host that supports ASGI / Uvicorn.
Then enter the deployed base URL (or its `/manifest.json` URL) in Brio's
add-on installer.

A local `127.0.0.1` URL works only on the same computer and is not a public
manifest URL. This project has not been deployed or published by this archive.

## Known limitations

- Internet Archive is a broad archive, not a curated commercial music catalog.
- Not every item is downloadable, and not every audio file is lossless.
- The first matching lossless file is preferred; otherwise the largest
  supported audio file is selected.
- Download availability and licensing are governed by each item's own
  metadata and rights statement. `allowDownloads: 1` enables Brio's download
  UI; it does not override restrictions.
- Search result enrichment currently fetches metadata per item and may be
  slower than a production implementation.

## Deploy with Render

1. Create a GitHub repository and upload all files in this folder to its root.
2. In Render, choose **New → Blueprint** and connect that GitHub repository.
3. Render detects `render.yaml`; review the service and deploy it.
4. When deployment finishes, open the service's public `onrender.com` URL.
5. Check that `/health` returns `{"ok": true, ...}` and `/manifest.json` returns the add-on manifest.
6. Paste the public base URL (or add `/manifest.json`) into Brio's add-on installer.

The free hosting plan may sleep when idle and can have cold-start delays. Availability and plan limits are controlled by Render and may change.
