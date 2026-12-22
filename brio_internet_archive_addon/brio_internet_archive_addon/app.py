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
        raise HTTPException(
            status_code=502,
            detail=f"Invalid Internet Archive response: {exc}"
        )

        "encrypted": False,
        "audioMode": "Stereo",
    }

@app.get("/health")
async def health():
    return {"ok": True, "service": "Brio Internet Archive Add-on"}
