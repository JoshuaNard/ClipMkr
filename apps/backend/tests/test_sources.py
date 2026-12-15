"""Exercise both video adapters without contacting external services."""

import json
import socket
from datetime import date
from io import BytesIO
from unittest.mock import MagicMock, Mock
from urllib.parse import parse_qs, urlsplit

import pytest

from studio import sources

INDEX = "https://media.example.org/clips/index.json"
ROW = {
    "title": "Carrion crows",
    "creator": "Elfix",
    "event_date": "2024-02-03",
    "tags": ["Vincennes"],
    "url": "https://media.example.org/clips/crows.mp4",
    "permission": "public_domain",
    "license": "CC0",
}


@pytest.fixture
def catalog(monkeypatch: pytest.MonkeyPatch) -> sources.Candidate:
    monkeypatch.setenv("MEDIA_CATALOGS", json.dumps({"team": INDEX}))
    return sources.Candidate(source="team", **ROW)


def test_discover_then_disable_catalog(
    catalog: sources.Candidate, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert sources.available() == ["commons", "team"]
    index = Mock(
        return_value=[
            None,
            {},
            ROW,
            {**ROW, "title": "Other recording"},
            {**ROW, "permission": "unknown"},
            {**ROW, "creator": ""},
            {**ROW, "license": "restricted"},
            {**ROW, "tags": ["Vincennes", "AI-generated"]},
            {**ROW, "generated": True},
            {**ROW, "source": "other"},
        ]
    )
    monkeypatch.setattr(sources, "_index", index)
    found = sources.search("team", "Crows Vincennes")
    assert found == [catalog]
    assert found[0].event_date == date(2024, 2, 3)
    assert found[0].suffix == ".mp4"
    index.assert_called_once_with(INDEX)
    monkeypatch.delenv("MEDIA_CATALOGS")
    assert not sources.authorized(catalog)
    with pytest.raises(sources.SourceError):
        sources.download(catalog, BytesIO(), 123)
    with pytest.raises(sources.SourceError):
        sources.search("https://media.example.org", "Crows")
    index.assert_called_once()


@pytest.mark.parametrize(
    "url",
    [
        "http://media.example.org/clips/crows.mp4",
        "https://other.example.org/clips/crows.mp4",
        "https://media.example.org/clips/../crows.mp4",
        "https://media.example.org/clips/%2e%2E/crows.mp4",
        "https://media.example.org/clips/..%252Fcrows.mp4",
        "https://media.example.org/clips/crows.mp4?token=private",
        "https://media.example.org/clips/crows.mp4#fragment",
        "https://media.example.org/clips/readme.txt",
        "https://media.example.org/clips/secrets.mp3",
        "https://media.example.org/clips/other.m3u8",
        "https://name@media.example.org/clips/crows.mp4",
        "https://media.example.org:8443/clips/crows.mp4",
    ],
)
def test_safe_media_url(catalog: sources.Candidate, url: str) -> None:
    assert not sources.authorized(catalog.model_copy(update={"url": url}))


def test_commons_filter(monkeypatch: pytest.MonkeyPatch) -> None:
    url = "https://upload.wikimedia.org/wikipedia/commons/c/cc/Bois_de_Vincennes%2C_Carrion_crows_vocalizing.webm"
    fields = {
        "License": {"value": "cc0"},
        "LicenseShortName": {"value": "CC0"},
        "Artist": {"value": "<a href='//example.org'>Elfix</a>"},
        "Restrictions": {"value": ""},
        "AttributionRequired": {"value": "false"},
        "DateTimeOriginal": {"value": "2024-02-03"},
    }
    video = {
        "size": 6601189,
        "url": url + "?utm_source=commons.wikimedia.org",
        "mime": "video/webm",
        "extmetadata": fields,
    }
    items = [
        video,
        {**video, "mime": "image/jpeg"},
        {**video, "url": url + "?sig=secret"},
        {**video, "extmetadata": {}},
        {**video, "extmetadata": {**fields, "License": {"value": "cc-by-sa-4.0"}}},
        {**video, "extmetadata": {**fields, "Restrictions": {"value": "restricted"}}},
        {**video, "extmetadata": {**fields, "ImageDescription": {"value": "AI generated video"}}},
    ]
    pages = [{"title": "File:Carrion crows.webm", "imageinfo": [item]} for item in items]
    index = Mock(return_value={"query": {"pages": pages}})
    monkeypatch.setattr(sources, "_index", index)
    (candidate,) = sources.search("commons", "Carrion crows")
    query = parse_qs(urlsplit(index.call_args.args[0]).query)
    assert query["gsrsearch"] == ["carrion crows filetype:video"]
    assert (candidate.title, candidate.creator, candidate.url) == (
        "Carrion crows.webm",
        "Elfix",
        url,
    )
    assert candidate.event_date == date(2024, 2, 3)
    assert sources.authorized(candidate)
    assert not sources.authorized(candidate.model_copy(update={"permission": "owned"}))


@pytest.mark.parametrize(
    "address", ["127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "::ffff:127.0.0.1", "224.0.1.1"]
)
def test_reject_mixed_dns_answers(monkeypatch: pytest.MonkeyPatch, address: str) -> None:
    answers = [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443)) for ip in ["8.8.8.8", address]
    ]
    monkeypatch.setattr(socket, "getaddrinfo", Mock(return_value=answers))
    with pytest.raises(sources.SourceError, match="public network"):
        sources._connection("media.example.org")


def test_resolve_only_once(monkeypatch: pytest.MonkeyPatch) -> None:
    resolve = Mock(return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))])
    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    connection = sources._connection("media.example.org")
    assert connection.host == "media.example.org"
    sock = Mock()
    monkeypatch.setattr(socket, "socket", Mock(return_value=sock))
    connection._create_connection((connection.host, 443))
    sock.connect.assert_called_once_with(("8.8.8.8", 443))
    resolve.assert_called_once()


@pytest.mark.parametrize(
    ("status", "mime", "size", "payload"),
    [
        (302, "video/mp4", None, b""),
        (200, "text/html", None, b"ok"),
        (200, "video/mp4", "4", b"abcd"),
        (200, "video/mp4", None, b"abcd"),
        (200, "video/mp4", "3", b"ab"),
        (200, "video/mp4", "3", b"abc"),
    ],
)
def test_bounded_download(
    catalog: sources.Candidate,
    monkeypatch: pytest.MonkeyPatch,
    status: int,
    mime: str,
    size: str | None,
    payload: bytes,
) -> None:
    connection = MagicMock()
    response = connection.getresponse.return_value.__enter__.return_value
    response.status = status
    response.headers.get_content_type.return_value = mime
    response.getheader.side_effect = {"Content-Length": size}.get
    response.read1.side_effect = BytesIO(payload).read1
    connect = Mock(return_value=connection)
    monkeypatch.setattr(sources, "_connection", connect)
    stream = BytesIO()
    if payload == b"abc":
        assert sources.download(catalog, stream, 3) == 3
        assert stream.getvalue() == payload
    else:
        with pytest.raises(sources.SourceError):
            sources.download(catalog, stream, 3)
    assert len(stream.getvalue()) <= 3
    connect.assert_called_once_with("media.example.org")
    connection.close.assert_called_once()
