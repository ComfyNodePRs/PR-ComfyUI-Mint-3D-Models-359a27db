"""Client for Mint's public model library. Standard library only, fixed hosts, no credentials."""

import json
import re
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

SEARCH_URL = "https://mint.gg/free-3d-models/search.json"
DOWNLOAD_URL = "https://mint.gg/free-3d-models/download/{slug}.glb"
PREVIEW_URL = "https://mint.gg/free-3d-models/{slug}.webp"
HOSTS = frozenset({"mint.gg", "cdn.mint.gg"})
USER_AGENT = "ComfyUI-Mint-3D-Models/0.1.0 (+https://github.com/mintdotgg/ComfyUI-Mint-3D-Models)"
MAX_FILE_BYTES = 150 * 1024 * 1024
MAX_PICTURE_BYTES = 10 * 1024 * 1024
MAX_ANSWER_BYTES = 2 * 1024 * 1024
TIMEOUT_SECONDS = 60
STYLES = ("realistic", "low-poly")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


class LibraryError(Exception):
    """A message that can be shown to the person as it is."""


def _allowed(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.hostname in HOSTS and parts.port in (None, 443)


class _SameHosts(HTTPRedirectHandler):
    """Follows a redirect only to Mint's own hosts over HTTPS."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _allowed(newurl):
            raise LibraryError("The library sent the download to an unknown address, so it was stopped.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = build_opener(_SameHosts)


def _get(url: str, limit: int) -> bytes | None:
    """The body, or None when it is larger than `limit`."""
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    try:
        with _opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            if int(response.headers.get("Content-Length") or 0) > limit:
                return None
            body = response.read(limit + 1)
            return None if len(body) > limit else body
    except HTTPError as error:
        if error.code == 404:
            raise LibraryError("The library has no such model or picture any more. Search again.") from None
        if error.code == 429:
            raise LibraryError("The library is busy: too many searches from this address. Try again in a minute.") from None
        if error.code == 400:
            raise LibraryError(_reason(error)) from None
        raise LibraryError(f"The library answered with status {error.code}. Try again later.") from None
    except (URLError, TimeoutError, OSError):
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
    except (TypeError, ValueError):
        raise LibraryError(f"{name} must be a number.") from None
    if number != int(number) or not low <= number <= high:
        raise LibraryError(f"{name} must be a whole number from {low} to {high}.")
    return int(number)


def search(query: Any, style: Any = None, max_triangles: Any = None, limit: Any = None) -> dict[str, Any]:
    words = " ".join(str(query or "").split())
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
    except (ValueError, KeyError, TypeError):
        raise LibraryError("The library sent an answer this plugin cannot read. Try again later.") from None
    return {
        "query": words,
        "match": answer.get("match", "related"),
        "named_total": answer.get("namedTotal", 0),
        "total": answer.get("total", len(models)),
        "models": models,
    }


def _model(model: dict[str, Any]) -> dict[str, Any]:
    maker = model.get("madeBy") or ""
    return {
        "slug": model["pageUrl"].rstrip("/").rsplit("/", 1)[-1],
        "name": model["name"],
        "made_by": maker,
        "ai_generated": maker == "Mint",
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
        raise LibraryError("This model's file is larger than 150 MB. Set result to another number.")
    if body[:4] != b"glTF":
        raise LibraryError("The library did not send a GLB file for this model. Set result to another number.")
    return body


def preview_picture(slug: Any) -> bytes | None:
    """The preview as WebP bytes, or None when there is none. A missing picture should not stop a workflow."""
    try:
        return _get(PREVIEW_URL.format(slug=quote(checked_slug(slug))), MAX_PICTURE_BYTES)
    except LibraryError:
        return None
