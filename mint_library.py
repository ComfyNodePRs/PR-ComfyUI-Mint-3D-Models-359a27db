"""Client for Mint's public model library. Standard library only, fixed hosts, no credentials."""

import json
import math
import re
import time
from http.client import HTTPException
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

SEARCH_URL = "https://mint.gg/free-3d-models/search.json"
DOWNLOAD_URL = "https://mint.gg/free-3d-models/download/{slug}.glb"
PREVIEW_URL = "https://mint.gg/free-3d-models/{slug}.webp"
HOSTS = frozenset({"mint.gg", "cdn.mint.gg"})
USER_AGENT = "ComfyUI-Mint-3D-Models/0.1.0 (+https://github.com/mintdotgg/ComfyUI-Mint-3D-Models)"
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_PICTURE_BYTES = 10 * 1024 * 1024
MAX_ANSWER_BYTES = 2 * 1024 * 1024
TIMEOUT_SECONDS = 30
TOTAL_SECONDS = 180
STYLES = ("realistic", "stylized", "low-poly")
CHUNK_BYTES = 256 * 1024
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


class LibraryError(Exception):
    """A message that can be shown to the person as it is."""


def _allowed(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.hostname in HOSTS and parts.port in (None, 443)


class _SameHosts(HTTPRedirectHandler):
    """Follows a redirect only to Mint's own hosts over HTTPS, and only to the model that was asked for."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _allowed(newurl):
            raise LibraryError("The library sent the download to an unknown address, so it was stopped.")
        # For an unknown slug the library may offer the closest model. That is not what was asked for.
        given, asked = headers.get("X-Mint-Model"), urlsplit(req.full_url).path.rsplit("/", 1)[-1].removesuffix(".glb")
        if given and given != asked:
            raise LibraryError(f'There is no model with the slug "{asked}". The closest one is "{given}".')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = build_opener(_SameHosts)


def _get(url: str, limit: int) -> bytes | None:
    """The whole body, or None when it is larger than `limit`. Never a part of it."""
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    deadline = time.monotonic() + TOTAL_SECONDS
    try:
        with _opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            length = response.headers.get("Content-Length") or ""
            expected = int(length) if length.isdigit() else None
            if expected is not None and expected > limit:
                return None
            parts, size = [], 0
            while part := response.read(CHUNK_BYTES):
                size += len(part)
                if size > limit:
                    return None
                if time.monotonic() > deadline:
                    raise LibraryError("The library took too long to answer. Try again later.")
                parts.append(part)
            if expected is not None and size != expected:
                raise LibraryError("The connection to the library was cut off. Try again.")
            return b"".join(parts)
    except HTTPError as error:
        if error.code == 404:
            raise LibraryError("The library has no such model or picture any more. Search again.") from None
        if error.code == 429:
            raise LibraryError("The library is busy: too many searches from this address. Try again in a minute.") from None
        if error.code == 400:
            raise LibraryError(_reason(error)) from None
        raise LibraryError(f"The library answered with status {error.code}. Try again later.") from None
    except (URLError, HTTPException, OSError, ValueError):
        raise LibraryError("The library at mint.gg could not be reached. Try again later.") from None


def _reason(error: HTTPError) -> str:
    try:
        return str(json.loads(error.read(4096))["error"])
    except (ValueError, KeyError, TypeError, OSError):
        return "The library did not accept this search."


def _whole(value: Any, name: str, low: int, high: int) -> int | None:
    """A whole number in range, or None for no value."""
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise LibraryError(f"{name} must be a number.") from None
    if not math.isfinite(number) or number != int(number) or not low <= number <= high:
        raise LibraryError(f"{name} must be a whole number from {low} to {high}.")
    return int(number)


def search(query: Any, style: Any = None, max_triangles: Any = None, limit: Any = None) -> dict[str, Any]:
    words = " ".join(str(query or "").encode("utf-8", "ignore").decode().split())
    if not words:
        raise LibraryError("Say which object to look for, in one or two plain English words.")
    if style and style not in STYLES:
        raise LibraryError(f"style must be one of {', '.join(STYLES)}.")
    asked: dict[str, Any] = {"q": words[:80], "limit": _whole(limit, "limit", 1, 12) or 6}
    if style:
        asked["style"] = style
    if triangles := _whole(max_triangles, "max_triangles", 1, 999_999_999):
        asked["max_triangles"] = triangles
    body = _get(f"{SEARCH_URL}?{urlencode(asked)}", MAX_ANSWER_BYTES)
    try:
        answer = json.loads(body or b"")
        models = [_model(model) for model in answer["models"]]
    except (ValueError, KeyError, TypeError, AttributeError):
        raise LibraryError("The library sent an answer this plugin cannot read. Try again later.") from None
    return {
        "query": words,
        "match": answer.get("match", "related"),
        "named_total": answer.get("namedTotal", 0),
        "total": answer.get("total", len(models)),
        "models": models,
    }


def complete_glb(body: bytes) -> bool:
    """A GLB names its own length in bytes 8 to 12, so a cut-off file can be told from a whole one."""
    return len(body) >= 12 and body[:4] == b"glTF" and int.from_bytes(body[8:12], "little") <= len(body)


def _model(model: dict[str, Any]) -> dict[str, Any]:
    maker = model.get("madeBy") or ""
    return {
        "slug": model["pageUrl"].rstrip("/").rsplit("/", 1)[-1],
        "name": model["name"],
        "made_by": maker,
        # Mint's AI-made models are on its file host. The parts it builds with code, such as bolts, are on the website.
        "ai_generated": maker == "Mint" and urlsplit(model.get("glbUrl") or "").hostname == "cdn.mint.gg",
        "style": model.get("style"),
        "category": model.get("category"),
        "triangles": model.get("triangles"),
        "file_size_bytes": model.get("glbBytes"),
        "dimensions_in_file_meters": model.get("dimensionsMeters"),
        "page_url": model["pageUrl"],
        "preview_image_url": model.get("previewImageUrl"),
        "download_url": model.get("downloadUrl"),
    }


def checked_slug(slug: Any) -> str:
    """The slug becomes a file name, so it may only have small letters, digits and single hyphens."""
    name = str(slug or "")
    if len(name) > 200 or not SLUG.fullmatch(name):
        raise LibraryError("The library sent a model name this node cannot use as a file name.")
    return name


def model_file(slug: Any) -> bytes:
    body = _get(DOWNLOAD_URL.format(slug=quote(checked_slug(slug))), MAX_FILE_BYTES)
    if body is None:
        raise LibraryError("This model's file is larger than 50 MB. Set result to another number.")
    if not complete_glb(body):
        raise LibraryError("The library did not send a complete GLB file for this model. Try again, or set result to another number.")
    return body


def preview_picture(slug: Any) -> bytes | None:
    """The preview as WebP bytes, or None when there is none. A missing picture should not stop a workflow."""
    try:
        return _get(PREVIEW_URL.format(slug=quote(checked_slug(slug))), MAX_PICTURE_BYTES)
    except LibraryError:
        return None
