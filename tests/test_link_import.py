from pathlib import Path
from unittest.mock import patch

import pytest

from clipi.link_import import (
    LinkImportError,
    _validate_public_https_url,
    classify_video_url,
    download_direct_video,
)


def test_classifies_social_platform_page_links_separately_from_direct_files():
    assert classify_video_url("https://youtu.be/abc123") == "youtube"
    assert classify_video_url("https://www.youtube.com/watch?v=abc123") == "youtube"
    assert classify_video_url("https://fb.watch/abc123") == "facebook"
    assert classify_video_url("https://www.facebook.com/reel/123") == "facebook"
    assert classify_video_url("https://www.instagram.com/reel/123") == "instagram"
    assert classify_video_url("https://www.tiktok.com/@user/video/123") == "tiktok"
    assert classify_video_url("https://cdn.example.org/video.mp4?token=abc") == "direct"


def test_rejects_non_https_and_local_network_urls():
    with pytest.raises(LinkImportError, match="HTTPS"):
        _validate_public_https_url("http://media.example.org/video.mp4")
    with pytest.raises(LinkImportError, match="Local-network"):
        _validate_public_https_url("https://localhost/video.mp4")
    with pytest.raises(LinkImportError, match="public internet"):
        with patch("clipi.link_import.socket.getaddrinfo", return_value=[(None, None, None, None, ("127.0.0.1", 443))]):
            _validate_public_https_url("https://media.example.org/video.mp4")


def test_downloads_a_direct_video_url_to_local_storage(tmp_path):
    body = b"0" * 512

    class FakeHeaders(dict):
        pass

    class FakeResponse:
        headers = FakeHeaders({"Content-Type": "video/mp4", "Content-Length": str(len(body))})

        def __init__(self):
            self.remaining = body

        def geturl(self):
            return "https://cdn.example.org/clip.mp4"

        def read(self, size):
            chunk, self.remaining = self.remaining[:size], self.remaining[size:]
            return chunk

        def close(self):
            pass

    class FakeOpener:
        def open(self, request, timeout=0):
            return FakeResponse()

    with patch("clipi.link_import._validate_public_https_url"), patch("clipi.link_import._build_opener", return_value=FakeOpener()):
        result = download_direct_video("https://cdn.example.org/clip.mp4", tmp_path)

    assert result.is_file()
    assert result.suffix == ".mp4"
    assert result.read_bytes() == body


def test_rejects_social_platform_pages_without_scraping(tmp_path):
    with pytest.raises(LinkImportError, match="Facebook page link"):
        download_direct_video("https://www.facebook.com/watch/?v=123", tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_cancelled_download_removes_partial_file(tmp_path):
    body = b"1" * 1024
    cancelled = {"value": False}

    class FakeHeaders(dict):
        pass

    class FakeResponse:
        headers = FakeHeaders({"Content-Type": "video/mp4", "Content-Length": str(len(body) * 2)})

        def __init__(self):
            self.remaining = body * 2

        def geturl(self):
            return "https://cdn.example.org/clip.mp4"

        def read(self, size):
            chunk, self.remaining = self.remaining[:size], self.remaining[size:]
            return chunk

        def close(self):
            pass

    class FakeOpener:
        def open(self, request, timeout=0):
            return FakeResponse()

    def progress(_received, _total):
        cancelled["value"] = True

    with patch("clipi.link_import._validate_public_https_url"), patch("clipi.link_import._build_opener", return_value=FakeOpener()):
        with pytest.raises(InterruptedError):
            download_direct_video(
                "https://cdn.example.org/clip.mp4", tmp_path,
                progress=progress, cancel=lambda: cancelled["value"],
            )

    assert not list(tmp_path.iterdir())
