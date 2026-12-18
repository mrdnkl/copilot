"""Merge remote playlists, filter categories, and keep reachable streams."""

import os
import re
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit, urlunsplit
from urllib.request import Request, urlopen


# Add any number of remote M3U, M3U8, or plain-text URL-list sources here.
PLAYLIST_SOURCES = [
    "https://raw.githubusercontent.com/mrdnkl/1ptv-curated/refs/heads/main/FINAL_IPTV_ACTIVE.m3u",
]

# Set each category to True to include it or False to exclude it.
CATEGORY_ENABLED = {
    "sports": True,
    "news": False,
    "entertainment": False,
    "general": True,
}

# Match these terms in group-title first, then fall back to the channel name.
CATEGORY_KEYWORDS = {
    "sports": ("sports", "football", "cricket", "tennis", "soccer"),
    "news": ("news",),
    "entertainment": ("entertainment",),
}

OUTPUT_DIRECTORY = "."
COMBINED_OUTPUT_FILE = "live_combined.m3u"
REQUEST_TIMEOUT = 25
MAX_WORKERS = 12
MAX_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 0.5
MAX_HLS_MANIFEST_BYTES = 1024 * 1024
RETRYABLE_HTTP_STATUSES = {408, 429, 500, 502, 503, 504}
HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Cache-Control": "no-cache",
}


@dataclass(frozen=True)
class PlaylistEntry:
    extinf: str
    directives: tuple
    url: str
    category: str


def _category_for(extinf):
    match = re.search(r'group-title="([^"]*)"', extinf, re.IGNORECASE)
    group = match.group(1).strip().lower() if match else ""
    title = extinf.partition(",")[2].lower()
    for text in (group, title):
        for category, keywords in CATEGORY_KEYWORDS.items():
            if any(
                re.search(rf"(?<!\w){re.escape(keyword)}(?!\w)", text)
                for keyword in keywords
            ):
                return category
    return "general"


def _parse_m3u(text):
    entries = []
    current_extinf = None
    directives = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#EXTINF:"):
            current_extinf = line
            directives = []
        elif line.startswith(("#KODIPROP:", "#EXTVLCOPT:")) and current_extinf:
            directives.append(line)
        elif not line.startswith("#") and current_extinf:
            entries.append(
                PlaylistEntry(
                    extinf=current_extinf,
                    directives=tuple(directives),
                    url=line,
                    category=_category_for(current_extinf),
                )
            )
            current_extinf = None
            directives = []
    return entries


def _parse_text_urls(text):
    entries = []
    for line in text.splitlines():
        url = line.strip()
        if not url or url.startswith("#"):
            continue
        title = os.path.basename(urlsplit(url).path) or url
        extinf = f"#EXTINF:-1,{title}"
        entries.append(
            PlaylistEntry(
                extinf=extinf,
                directives=(),
                url=url,
                category=_category_for(extinf),
            )
        )
    return entries


def parse_playlist(text):
    """Parse M3U content, or treat non-M3U text as one URL per line."""
    if "#EXTINF:" in text:
        return _parse_m3u(text)
    return _parse_text_urls(text)


def _request_url(url):
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"Unsupported URL: {url!r}")

    hostname = parsed.hostname.encode("idna").decode("ascii")
    if ":" in hostname:
        hostname = f"[{hostname}]"

    userinfo = ""
    if parsed.username is not None:
        userinfo = quote(parsed.username, safe="")
        if parsed.password is not None:
            userinfo += f":{quote(parsed.password, safe='')}"
        userinfo += "@"
    port = f":{parsed.port}" if parsed.port is not None else ""
    netloc = f"{userinfo}{hostname}{port}"

    path = quote(parsed.path, safe="/%:@!$&'()*+,;=-._~")
    query = quote(parsed.query, safe="/?@!$&'()*+,;=-._~%")
    fragment = quote(parsed.fragment, safe="/?@!$&'()*+,;=-._~%")
    return urlunsplit((parsed.scheme, netloc, path, query, fragment))


def _fetch_source(source_url):
    request = Request(_request_url(source_url), headers=HEADERS)
    _, _, body = _request_with_retries(request, read_source=True)
    text = body.decode("utf-8-sig", errors="replace")
    return parse_playlist(text)


def _request_with_retries(request, *, read_source=False, check_hls=False):
    for attempt in range(MAX_ATTEMPTS):
        try:
            with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                content_type = response.headers.get("Content-Type", "").lower()
                is_hls = check_hls and (
                    _is_hls_url(request.full_url) or "mpegurl" in content_type
                )
                if read_source:
                    body = response.read()
                elif is_hls:
                    body = response.read(MAX_HLS_MANIFEST_BYTES)
                else:
                    body = b""
                return response.status, content_type, body
        except HTTPError as error:
            if error.code not in RETRYABLE_HTTP_STATUSES or attempt == MAX_ATTEMPTS - 1:
                raise
            error.close()
        except (URLError, TimeoutError, OSError, HTTPException):
            if attempt == MAX_ATTEMPTS - 1:
                raise
        time.sleep(RETRY_DELAY_SECONDS * (attempt + 1))
    raise RuntimeError("Request retry loop ended unexpectedly.")


def _is_hls_url(stream_url):
    return urlsplit(stream_url).path.lower().endswith(".m3u8")


def _is_valid_hls_manifest(content):
    text = content.decode("utf-8-sig", errors="replace")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return bool(lines and lines[0] == "#EXTM3U" and any(not line.startswith("#") for line in lines[1:]))


def _stream_is_available(stream_url):
    parsed = urlsplit(stream_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False

    try:
        request = Request(_request_url(stream_url), headers=HEADERS)
        status, content_type, body = _request_with_retries(request, check_hls=True)
        if _is_hls_url(stream_url) or "mpegurl" in content_type:
            return _is_valid_hls_manifest(body)
        return status < 400
    except HTTPError:
        return False
    except (URLError, TimeoutError, OSError, HTTPException):
        return False


def _render_playlist(entries):
    lines = ["#EXTM3U", f"# Streams Count: {len(entries)}", ""]
    for entry in entries:
        lines.append(entry.extinf)
        lines.extend(entry.directives)
        lines.append(entry.url)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _write_outputs(entries):
    output_contents = {}
    for category, enabled in CATEGORY_ENABLED.items():
        if not enabled:
            continue
        category_entries = [
            entry for entry in entries if entry.category == category
        ]
        output_file = os.path.join(OUTPUT_DIRECTORY, f"live_{category}.m3u")
        output_contents[output_file] = _render_playlist(category_entries)

    combined_file = os.path.join(OUTPUT_DIRECTORY, COMBINED_OUTPUT_FILE)
    output_contents[combined_file] = _render_playlist(entries)

    os.makedirs(OUTPUT_DIRECTORY, exist_ok=True)
    temporary_files = {}
    try:
        for output_file, content in output_contents.items():
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=OUTPUT_DIRECTORY,
                prefix=".live-playlist-",
                suffix=".tmp",
                delete=False,
            ) as output:
                temporary_files[output_file] = output.name
                output.write(content)

        for output_file, temporary_file in temporary_files.items():
            os.replace(temporary_file, output_file)

        for category, enabled in CATEGORY_ENABLED.items():
            if enabled:
                continue
            obsolete_file = os.path.join(OUTPUT_DIRECTORY, f"live_{category}.m3u")
            if os.path.exists(obsolete_file):
                os.remove(obsolete_file)
    finally:
        for temporary_file in temporary_files.values():
            if os.path.exists(temporary_file):
                os.remove(temporary_file)

    for category, enabled in CATEGORY_ENABLED.items():
        if not enabled:
            continue
        output_file = os.path.join(OUTPUT_DIRECTORY, f"live_{category}.m3u")
        count = sum(entry.category == category for entry in entries)
        print(f"Wrote {count} streams to {output_file}")
    print(f"Wrote {len(entries)} streams to {combined_file}")


def check_playlists():
    candidates = []
    failed_sources = []
    for source_url in PLAYLIST_SOURCES:
        try:
            source_entries = _fetch_source(source_url)
            candidates.extend(
                entry
                for entry in source_entries
                if CATEGORY_ENABLED.get(entry.category, False)
            )
            print(f"Read {len(source_entries)} entries from {source_url}")
        except (HTTPError, URLError, TimeoutError, OSError) as error:
            print(f"Warning: could not read {source_url}: {error}")
            failed_sources.append(source_url)

    if failed_sources:
        print("Playlist outputs were left unchanged because one or more sources failed.")
        return 1

    unique_urls = list(dict.fromkeys(entry.url for entry in candidates))
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        availability = dict(zip(unique_urls, executor.map(_stream_is_available, unique_urls)))

    available = [entry for entry in candidates if availability[entry.url]]
    for stream_url in unique_urls:
        if not availability[stream_url]:
            print(f"Unavailable stream: {stream_url}")

    if not available:
        print("No enabled, reachable streams found; writing empty playlists to clear stale entries.")

    _write_outputs(available)
    return len(available)


if __name__ == "__main__":
    check_playlists()
