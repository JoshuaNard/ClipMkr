"""Worker-only video discovery. A prompt can select a source, never a network target."""

import html
import ipaddress
import json
import os
import re
import socket
import time
from contextlib import closing
from datetime import date
from http.client import HTTPException, HTTPSConnection
from io import BytesIO
from pathlib import PurePosixPath
from typing import Annotated, BinaryIO
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

_COMMONS = "https://commons.wikimedia.org/w/api.php"
_UPLOADS = "https://upload.wikimedia.org/wikipedia/commons/"
_PUBLIC_LICENSES = {"cc0": "CC0", "pd": "Public domain"}
_RIGHTS = {"owned", "licensed", "explicitly_authorized", "public_domain"}
_SUFFIXES = {".mp4", ".webm", ".mov", ".m4v", ".mkv", ".avi", ".ogv"}
_MAX_VIDEO = 256 * 1024**2
_MAX_INDEX = 2 * 1024**2
_LABEL = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
_SYNTHETIC = re.compile(
    r"\b(?:ai[ -]?(?:generated|created)|generative ai|synthetic (?:video|footage)|"
    r"animations?|animated|cgi|computer[ -]generated|renderings?|3d render|deepfake)\b",
    re.I,
)


class SourceError(Exception):
    """Safe to show to the operator. Network details and payloads stay private."""


class Candidate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    source: _LABEL
    title: _LABEL
    url: str = Field(max_length=2048)
    creator: _LABEL
    license: _LABEL
    permission: _LABEL
    tags: list[_LABEL] = Field(default_factory=list, max_length=40)
    event_date: date | None = None
    generated: bool = Field(default=False, strict=True)

    @property
    def suffix(self) -> str:
        return PurePosixPath(urlsplit(self.url).path).suffix.lower()


def _valid_url(url: str) -> bool:
    # Only bare, canonical HTTPS URLs. No tokens, fragments, custom ports or path traversal.
    if len(url) > 2048 or not re.fullmatch(
        r"https://(?:[a-z0-9-]{1,63}\.)+[a-z]{2,63}/[!-~]+", url
    ):
        return False
    if re.search(r"[?#\\]|%(?![a-fA-F\d]{2})|%(?:2f|5c|25)", url, re.I):
        return False
    path = unquote(urlsplit(url).path)
    return path.isprintable() and not set(path.split("/")[1:]) & {"", ".", ".."}


def _catalogs() -> dict[str, str]:
    try:
        configured = json.loads(os.getenv("MEDIA_CATALOGS", "{}"))
    except (ValueError, RecursionError):
        return {}
    if not isinstance(configured, dict):
        return {}
    return {
        key: url
        for key, url in configured.items()
        if re.fullmatch("[a-z][a-z0-9_-]{0,31}", key)
        and key
        not in {
            "local",
            "commons",
            "auto",
            "all",
            "online",
            "library",
            "uploads",
            "wikimedia",
            "internet",
            "web",
        }
        and isinstance(url, str)
        and _valid_url(url)
    }


def available() -> list[str]:
    return ["commons", *_catalogs()]


def authorized(candidate: Candidate) -> bool:
    """Recheck stored metadata against current operator settings without making a request."""
    if (
        candidate.permission not in _RIGHTS
        or candidate.license.casefold() in {"unknown", "restricted", "none", "n/a"}
        or candidate.creator.casefold() in {"unknown", "none", "n/a"}
        or candidate.generated
        or _SYNTHETIC.search(" ".join([candidate.title, *candidate.tags]).replace("_", " "))
        or not _valid_url(candidate.url)
        or candidate.suffix not in _SUFFIXES
    ):
        return False
    if candidate.source == "commons":
        return (
            candidate.permission == "public_domain"
            and candidate.license in _PUBLIC_LICENSES.values()
            and candidate.url.startswith(_UPLOADS)
        )
    index = _catalogs().get(candidate.source)
    return bool(index and candidate.url.startswith(index.rpartition("/")[0] + "/"))


def _connection(host: str) -> HTTPSConnection:
    # Validate the full answer and dial its numeric address directly. HTTPSConnection
    # still uses the original hostname for TLS verification, SNI and the Host header.
    answers = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    for _, _, _, _, address in answers:
        ip = ipaddress.ip_address(address[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback:
            raise SourceError("The media server must have a public network address.")
    if not answers:
        raise SourceError("The media server has no network address.")
    family, kind, proto, _, address = min(answers, key=lambda a: a[0] != socket.AF_INET)
    connection = HTTPSConnection(host, timeout=8)

    def dial(*args: object) -> socket.socket:
        sock = socket.socket(family, kind, proto)
        try:
            sock.settimeout(8)
            sock.connect(address)
            return sock
        except OSError:
            sock.close()
            raise

    connection._create_connection = dial
    return connection


def _fetch(url: str, stream: BinaryIO, limit: int, *, video: bool) -> int:
    target = urlsplit(url)
    deadline = time.monotonic() + (60 if video else 15)
    headers = {
        "User-Agent": "ClipMkr/0.2 (https://github.com/JoshuaNard/ClipMkr)",
        "Accept": "video/*, application/ogg, application/octet-stream"
        if video
        else "application/json",
    }
    try:
        with closing(_connection(target.hostname or "")) as connection:
            path = target.path + ("?" + target.query if target.query else "")
            connection.request("GET", path, headers=headers)
            with connection.getresponse() as response:
                if (
                    response.status != 200
                    or response.getheader("Content-Encoding", "identity") != "identity"
                ):
                    raise SourceError("The media server declined the request or redirected it.")
                mime = response.headers.get_content_type()
                if video and not (
                    mime.startswith("video/")
                    or mime in {"application/ogg", "application/octet-stream"}
                ):
                    raise SourceError("The source did not return a video.")
                length = response.getheader("Content-Length")
                if length is not None and not 0 < int(length) <= limit:
                    raise SourceError("The media response is empty or too large.")
                total = 0
                while chunk := response.read1(min(limit - total + 1, 65536)):
                    if time.monotonic() > deadline or total + len(chunk) > limit:
                        raise SourceError("The media download exceeded its time or size limit.")
                    if stream.write(chunk) != len(chunk):
                        raise SourceError("Unable to save the downloaded media.")
                    total += len(chunk)
                if not total or (length is not None and total != int(length)):
                    raise SourceError("The media response was incomplete.")
                return total
    except (OSError, HTTPException, ValueError) as exc:
        raise SourceError("Could not read the media server response.") from exc


def _index(url: str) -> object:
    data = BytesIO()
    _fetch(url, data, _MAX_INDEX, video=False)
    try:
        return json.loads(data.getvalue())
    except (ValueError, RecursionError) as exc:
        raise SourceError("The source did not provide valid JSON.") from exc


def _commons(words: list[str]) -> list[Candidate]:
    params = urlencode(
        {
            "action": "query",
            "format": "json",
            "formatversion": 2,
            "generator": "search",
            "gsrsearch": " ".join(words) + " filetype:video",
            "gsrnamespace": 6,
            "gsrlimit": 20,
            "prop": "imageinfo",
            "iiprop": "url|mime|extmetadata|size",
            "iiextmetadatafilter": "License|LicenseShortName|Restrictions|Artist|DateTimeOriginal|AttributionRequired|Categories|ImageDescription",
        }
    )
    result = _index(f"{_COMMONS}?{params}")
    if not isinstance(result, dict) or "error" in result:
        raise SourceError("Wikimedia Commons search is unavailable. Try again later.")
    pages = result.get("query", {})
    if not isinstance(pages, dict) or not isinstance(pages.get("pages", []), list):
        raise SourceError("Unexpected Wikimedia Commons search response.")
    matches = []
    for page in pages.get("pages", []):
        try:
            item = page["imageinfo"][0]
            if not item["mime"].startswith("video/") or not 0 < item["size"] <= _MAX_VIDEO:
                continue
            meta = item["extmetadata"]
            fields = {
                k: html.unescape(re.sub("<[^>]*>", "", v["value"])).strip() for k, v in meta.items()
            }
            license_name = _PUBLIC_LICENSES.get(fields["License"].casefold())
            if (
                not license_name
                or license_name != fields["LicenseShortName"]
                or fields.get("Restrictions")
                or fields.get("AttributionRequired", "").lower() != "false"
                or _SYNTHETIC.search(
                    fields.get("Categories", "") + " " + fields.get("ImageDescription", "")
                )
            ):
                continue
            # MediaWiki appends analytics parameters to otherwise stable original URLs.
            url, _, query = item["url"].partition("?")
            if any(
                not key.startswith("utm_") for key, _ in parse_qsl(query, keep_blank_values=True)
            ):
                continue
            recorded = fields.get("DateTimeOriginal", "")
            candidate = Candidate(
                source="commons",
                title=page["title"].removeprefix("File:"),
                url=url,
                creator=fields["Artist"],
                license=license_name,
                permission="public_domain",
                event_date=recorded if re.fullmatch(r"\d{4}-\d\d-\d\d", recorded) else None,
            )
            if authorized(candidate):
                matches.append(candidate)
        except (KeyError, AttributeError, IndexError, TypeError, ValueError):
            continue
    return matches


def search(source: str, query: str) -> list[Candidate]:
    """Submit only subject terms to Commons. Match private catalog entries locally."""
    words = re.findall(r"[^\W_]+", query.casefold()[:200])
    if not words:
        return []
    if source == "commons":
        return _commons(words)
    index = _catalogs().get(source)
    if not index:
        raise SourceError("Choose a configured video source.")
    rows = _index(index)
    if not isinstance(rows, list) or len(rows) > 2000:
        raise SourceError("The video catalog needs a JSON array of at most 2,000 entries.")
    matches = []
    for row in rows:
        if not isinstance(row, dict) or "source" in row:
            continue
        try:
            candidate = Candidate(source=source, **row)
        except ValidationError:
            continue
        text = " ".join([candidate.title, *candidate.tags]).casefold()
        if authorized(candidate) and set(words).issubset(re.findall(r"[^\W_]+", text)):
            matches.append(candidate)
    return matches


def download(candidate: Candidate, stream: BinaryIO, limit: int) -> int:
    if not authorized(candidate):
        raise SourceError("The requested source or its permissions are unavailable.")
    return _fetch(candidate.url, stream, min(limit, _MAX_VIDEO), video=True)
