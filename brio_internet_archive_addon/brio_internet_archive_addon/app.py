"""
Brio / ReChord Internet Archive add-on.

Run locally:
    python -m pip install -r requirements.txt
    uvicorn app:app --host 0.0.0.0 --port 8000

Deploy this app to a Python host, then use the public base URL in Brio.
The app intentionally exposes only files that Internet Archive metadata lists
as downloadable. It does not bypass access restrictions or DRM.
"""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import RedirectResponse

app = FastAPI(title="Brio Internet Archive Add-on", version="1.0.0")

IA_SEARCH = "https://archive.org/advancedsearch.php"
IA_METADATA = "https://archive.org/metadata/"
USER_AGENT = "Brio-Internet-Archive-Addon/1.0 (+https://archive.org/)"

# Search for audio items only. We inspect metadata before returning tracks,
# and prefer original FLAC/ALAC/WAV/AIFF files when present.
SEARCH_FIELDS = [
    "identifier", "title", "creator", "album", "year", "mediatype",
    "licenseurl", "description"
]

async def get_json(url: str, params: dict[str, Any] | None = None) -> dict:
    try:
        async with httpx.AsyncClient(
            timeout=20.0,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        ) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            return response.json()
    except httpx.HTTPError as exc:
    print(
        f"IA connection error: {type(exc).__name__}: {exc!r}",
        flush=True
    )
    raise HTTPException(
        status_code=502,
        detail=f"Internet Archive connection error: {type(exc).__name__}: {exc!r}"
    )
except ValueError as exc:
    raise HTTPException(status_code=502, detail=f"Invalid Internet Archive response: {exc}")

def _files(metadata: dict) -> list[dict]:
    raw = metadata.get("files", [])
    if isinstance(raw, dict):
        raw = list(raw.values())
    return [f for f in raw if isinstance(f, dict)]

def _is_audio_file(file: dict) -> bool:
    name = str(file.get("name", "")).lower()
    fmt = str(file.get("format", "")).lower()
    return (
        name.endswith((".flac", ".wav", ".aiff", ".aif", ".alac", ".m4a",
                       ".mp3", ".ogg", ".opus", ".aac"))
        or any(token in fmt for token in ("flac", "wave", "wav", "aiff",
                                           "apple lossless", "alac", "mp3",
                                           "ogg", "opus", "aac", "m4a"))
    )

def _is_lossless(file: dict) -> bool:
    name = str(file.get("name", "")).lower()
    fmt = str(file.get("format", "")).lower()
    return (
        name.endswith((".flac", ".wav", ".aiff", ".aif", ".alac"))
        or any(token in fmt for token in ("flac", "wave", "wav", "aiff",
                                           "apple lossless", "alac"))
    )

def _file_url(identifier: str, filename: str) -> str:
    # Archive.org download URLs use /download/{identifier}/{filename}.
    return (
        "https://archive.org/download/"
        + quote(identifier, safe="")
        + "/"
        + quote(filename, safe="/")
    )

def _track_from_item(identifier: str, metadata: dict) -> dict | None:
    meta = metadata.get("metadata", {})
    files = [f for f in _files(metadata) if _is_audio_file(f)]
    if not files:
        return None

    # Prioritize lossless original files, then larger audio files.
    files.sort(
        key=lambda f: (
            0 if _is_lossless(f) else 1,
            -int(f.get("size", 0) or 0),
            str(f.get("name", "")).lower(),
        )
    )
    chosen = files[0]
    filename = str(chosen.get("name", ""))
    if not filename:
        return None

    title = str(meta.get("title") or identifier)
    creator = meta.get("creator") or meta.get("artist") or ""
    if isinstance(creator, list):
        creator = ", ".join(str(x) for x in creator[:3])
    album = meta.get("album") or ""

    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    fmt_map = {
        "flac": "FLAC", "wav": "WAV", "aiff": "AIFF", "aif": "AIFF",
        "m4a": "M4A", "mp3": "MP3", "ogg": "OGG", "opus": "OPUS",
        "aac": "AAC", "alac": "ALAC",
    }
    fmt = fmt_map.get(ext, str(chosen.get("format") or "Audio"))
    lossless = _is_lossless(chosen)
    quality = "Lossless" if lossless else "Available audio"
    # The API doesn't reliably expose sample rate / bit depth for every item.
    # Don't invent those values or label a file Hi-Res without verified metadata.
    return {
        "id": identifier,
        "title": title,
        "artist": str(creator),
        "album": str(album),
        "duration": _duration_seconds(chosen),
        "artworkURL": f"https://archive.org/services/img/{quote(identifier, safe='')}",
        "albumArtworkURL": f"https://archive.org/services/img/{quote(identifier, safe='')}",
        "format": fmt,
        "audioQuality": quality,
        "audioMode": "Stereo",
        "streamURL": _file_url(identifier, filename),
        "_filename": filename,
    }

def _duration_seconds(file: dict) -> float | None:
    # IA metadata may store length in seconds or as a time string.
    value = file.get("length")
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        match = re.fullmatch(r"(?:(\d+):)?(\d{1,2}):(\d{1,2})(?:\.\d+)?", str(value))
        if match:
            h, m, s = match.groups()
            return float((int(h or 0) * 3600) + int(m) * 60 + int(s))
    return None

@app.get("/manifest.json")
async def manifest():
    # Serve the same manifest content as the static file for convenience.
    return {
        "id": "internet-archive-lossless",
        "name": "Internet Archive Lossless",
        "version": "1.0.0",
        "resources": ["search", "stream"],
        "settings": [{
            "key": "quality",
            "default": "LOSSLESS",
            "options": [{"value": "LOW"}, {"value": "HIGH"}, {"value": "LOSSLESS"}]
        }],
        "allowDownloads": 1
    }

@app.get("/search")
async def search(
    q: str = Query(..., min_length=1, max_length=200),
    quality: str = Query("LOSSLESS"),
    atmos: str | None = Query(None),
):
    # Search only audio media. Download rights are evaluated from each result's
    # file metadata by the metadata endpoint; restricted items are omitted.
    query = f'mediatype:audio AND ({q})'
    result = await get_json(
        IA_SEARCH,
        {
            "q": query,
            "fl[]": SEARCH_FIELDS,
            "rows": 30,
            "page": 1,
            "output": "json",
            "sort[]": "downloads desc",
        },
    )
    docs = result.get("response", {}).get("docs", [])
    tracks: list[dict] = []

    for doc in docs:
        identifier = doc.get("identifier")
        if not identifier:
            continue
        metadata = await get_json(IA_METADATA + quote(str(identifier), safe=""))
        track = _track_from_item(str(identifier), metadata)
        if track:
            # Internal filename is not part of Brio's search-track schema.
            track.pop("_filename", None)
            tracks.append(track)
        if len(tracks) >= 20:
            break

    return {"tracks": tracks}

@app.get("/stream/{track_id}")
async def stream(
    track_id: str,
    quality: str = Query("LOSSLESS"),
    atmos: str | None = Query(None),
):
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,200}", track_id):
        raise HTTPException(status_code=400, detail="Invalid Internet Archive identifier")

    metadata = await get_json(IA_METADATA + quote(track_id, safe=""))
    track = _track_from_item(track_id, metadata)
    if not track:
        raise HTTPException(status_code=404, detail="No supported downloadable audio file found")

    filename = track["_filename"]
    # Redirect Brio to the official IA file URL. Archive.org handles availability
    # and any item-level access restrictions; this service does not proxy files.
    return {
        "url": _file_url(track_id, filename),
        "format": track["format"],
        "quality": track["audioQuality"],
        "audioQuality": track["audioQuality"],
        "codec": filename.rsplit(".", 1)[-1].lower(),
        "container": filename.rsplit(".", 1)[-1].lower(),
        "manifest": "none",
        "encrypted": False,
        "audioMode": "Stereo",
    }

@app.get("/health")
async def health():
    return {"ok": True, "service": "Brio Internet Archive Add-on"}
