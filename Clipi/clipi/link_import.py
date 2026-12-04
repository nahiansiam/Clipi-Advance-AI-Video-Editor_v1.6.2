"""Safe, local-first import of user-authorized direct video file URLs.

This module deliberately does not scrape YouTube/Facebook/Instagram pages or
bypass platform download controls. It accepts direct HTTPS media URLs only;
platform page URLs are classified so the UI can explain official access paths.
Downloaded media is saved on the user's PC and is never uploaded by Clipi.
"""
from __future__ import annotations

import ipaddress
import os
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

SUPPORTED_EXTENSIONS = {".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".wmv", ".flv", ".3gp"}
MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024

ProgressCallback = Callable[[int, int], None]
CancelCallback = Callable[[], bool]


class LinkImportError(RuntimeError):
    """A user-facing URL import or download error."""


def classify_video_url(url: str) -> str:
    """Return youtube/facebook/instagram/tiktok/direct/unknown for a URL."""
    try:
        parsed = urllib.parse.urlparse(str(url).strip())
    except ValueError:
        return "unknown"
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com") or host == "youtube-nocookie.com" or host.endswith(".youtube-nocookie.com"):
        return "youtube"
    if host == "fb.watch" or host == "facebook.com" or host.endswith(".facebook.com") or host == "fb.com" or host.endswith(".fb.com"):
        return "facebook"
    if host == "instagram.com" or host.endswith(".instagram.com"):
        return "instagram"
    if host == "tiktok.com" or host.endswith(".tiktok.com"):
        return "tiktok"
    if Path(urllib.parse.unquote(parsed.path)).suffix.lower() in SUPPORTED_EXTENSIONS:
        return "direct"
    return "unknown"


def _validate_public_https_url(url: str) -> urllib.parse.ParseResult:
    """Reject non-HTTPS, credential-bearing and non-public destinations."""
    try:
        parsed = urllib.parse.urlparse(str(url).strip())
    except ValueError as exc:
        raise LinkImportError("The video URL is not valid.") from exc
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise LinkImportError("For safety, Clipi accepts HTTPS video links only.")
    if parsed.username or parsed.password:
        raise LinkImportError("Do not include account credentials in a video URL.")
    try:
        port = parsed.port
    except ValueError as exc:
        raise LinkImportError("The video link contains an invalid network port.") from exc
    if port not in (None, 443):
        raise LinkImportError("The video link uses an unsupported network port.")

    host = parsed.hostname.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        raise LinkImportError("Local-network addresses cannot be used as video links.")
    try:
        address = ipaddress.ip_address(host)
        addresses = [address]
    except ValueError:
        try:
            resolved = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise LinkImportError(f"Could not resolve the video host: {host}") from exc
        addresses = []
        for item in resolved:
            try:
                addresses.append(ipaddress.ip_address(item[4][0]))
            except ValueError:
                continue
    if not addresses or any(not address.is_global for address in addresses):
        raise LinkImportError("The video host must resolve to a public internet address.")
    return parsed


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urljoin(req.full_url, newurl)
        _validate_public_https_url(target)
        return super().redirect_request(req, fp, code, msg, headers, target)


def _build_opener():
    return urllib.request.build_opener(_SafeRedirectHandler())


def _filename_from_response(response, final_url: str, content_type: str) -> str:
    disposition = response.headers.get("Content-Disposition", "")
    filename = ""
    if disposition:
        message = __import__("email.message", fromlist=["Message"]).Message()
        message["content-disposition"] = disposition
        filename = message.get_filename() or ""
    if not filename:
        filename = Path(urllib.parse.unquote(urllib.parse.urlparse(final_url).path)).name
    filename = Path(filename).name
    suffix = Path(filename).suffix.lower()
    mime_extension = {
        "video/mp4": ".mp4",
        "video/quicktime": ".mov",
        "video/x-matroska": ".mkv",
        "video/webm": ".webm",
        "video/x-msvideo": ".avi",
        "video/x-ms-wmv": ".wmv",
        "video/x-flv": ".flv",
        "video/3gpp": ".3gp",
    }.get(content_type.lower(), "")
    if suffix not in SUPPORTED_EXTENSIONS:
        suffix = mime_extension
    if not suffix:
        raise LinkImportError("The link did not return a supported video file (MP4, MOV, MKV, WebM, AVI, WMV, FLV or 3GP).")
    stem = Path(filename).stem if filename else "Clipi_Link_Import"
    stem = re.sub(r"[^\w .()\-]+", "_", stem, flags=re.UNICODE).strip(" ._") or "Clipi_Link_Import"
    return f"{stem[:100]}{suffix}"


def _unique_destination(folder: Path, filename: str) -> Path:
    target = folder / filename
    if not target.exists():
        return target
    stem, suffix = target.stem, target.suffix
    stamp = time.strftime("%Y%m%d_%H%M%S")
    target = folder / f"{stem}_{stamp}{suffix}"
    counter = 2
    while target.exists():
        target = folder / f"{stem}_{stamp}_{counter}{suffix}"
        counter += 1
    return target


def download_direct_video(
    url: str,
    destination_dir: str | Path,
    progress: ProgressCallback | None = None,
    cancel: CancelCallback | None = None,
    max_bytes: int = MAX_DOWNLOAD_BYTES,
) -> Path:
    """Download a direct public HTTPS video URL to disk without cloud upload."""
    clean_url = str(url).strip()
    kind = classify_video_url(clean_url)
    if kind in {"youtube", "facebook", "instagram", "tiktok"}:
        raise LinkImportError(
            f"This is a {kind.title()} page link, not a direct video file. Clipi does not scrape platform pages or bypass their download controls."
        )
    _validate_public_https_url(clean_url)
    if cancel and cancel():
        raise InterruptedError("Video link import cancelled.")

    request = urllib.request.Request(
        clean_url,
        headers={"User-Agent": "Clipi/1.6.2 (local video importer)", "Accept": "video/*,application/octet-stream;q=0.8,*/*;q=0.2"},
    )
    opener = _build_opener()
    try:
        response = opener.open(request, timeout=35)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise LinkImportError(f"Could not open the video link: {exc}") from exc

    target: Path | None = None
    temporary: Path | None = None
    try:
        final_url = response.geturl()
        _validate_public_https_url(final_url)
        content_type = response.headers.get("Content-Type", "application/octet-stream").split(";", 1)[0].strip().lower()
        if content_type.startswith("text/") or content_type in {"application/json", "application/xml", "text/html"}:
            raise LinkImportError("The link returned a webpage or text response, not a video file. Paste a direct video-file URL.")
        filename = _filename_from_response(response, final_url, content_type)
        try:
            total = int(response.headers.get("Content-Length", "0") or 0)
        except (TypeError, ValueError):
            total = 0
        if total > max_bytes:
            raise LinkImportError(f"The video is larger than Clipi's current {max_bytes // (1024**3)} GB import limit.")

        folder = Path(destination_dir).expanduser()
        folder.mkdir(parents=True, exist_ok=True)
        target = _unique_destination(folder, filename)
        temporary = target.with_suffix(target.suffix + ".part")
        received = 0
        with temporary.open("wb") as output:
            while True:
                if cancel and cancel():
                    raise InterruptedError("Video link import cancelled.")
                chunk = response.read(CHUNK_SIZE)
                if not chunk:
                    break
                received += len(chunk)
                if received > max_bytes:
                    raise LinkImportError("The video exceeded Clipi's maximum import size.")
                output.write(chunk)
                if progress:
                    progress(received, total)
        if received < 256:
            raise LinkImportError("The downloaded file is empty or too small to be a valid video.")
        if total and received != total:
            raise LinkImportError(f"The download was incomplete ({received:,} of {total:,} bytes). Please retry.")
        os.replace(temporary, target)
        return target
    except BaseException:
        if temporary:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
        raise
    finally:
        try:
            response.close()
        except Exception:
            pass
