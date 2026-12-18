"""Merge remote playlists, filter categories, and keep reachable streams."""

import os
import re
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import urlsplit


# Add any number of remote M3U, M3U8, or plain-text URL-list sources here.
PLAYLIST_SOURCES = [
    "https://raw.githubusercontent.com/sm-monirulislam/Upcoming-and-Live-Sports-Data/refs/heads/main/Sports_data.m3u",
    "https://raw.githubusercontent.com/Zaman-Topu/Ip-tv-Collection/main/FINAL_IPTV_ACTIVE.m3u",
]

# Set each category to True to include it or False to exclude it.
CATEGORY_ENABLED = {
    "sports": True,
    "news": False,
    "entertainment": False,
    "general": False,
}

OUTPUT_FILE = "live_sports.m3u"
REQUEST_TIMEOUT = 25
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
    if match:
        group = match.group(1).strip().lower()
        for category in CATEGORY_ENABLED:
            if category != "general" and category in group:
                return category

    title = extinf.partition(",")[2].lower()
    for category in CATEGORY_ENABLED:
        if category != "general" and category in title:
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


def _fetch_source(source_url):
    request = Request(source_url, headers=HEADERS)
    with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
        text = response.read().decode("utf-8-sig", errors="replace")
    return parse_playlist(text)


def _stream_is_available(stream_url):
    parsed = urlsplit(stream_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False

    try:
        request = Request(
            stream_url,
            headers={**HEADERS, "Range": "bytes=0-0"},
        )
        with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            return response.status < 400
    except HTTPError as error:
        return error.code == 416
    except (URLError, TimeoutError, OSError):
        return False


def _render_playlist(entries):
    lines = ["#EXTM3U", f"# Streams Count: {len(entries)}", ""]
    for entry in entries:
        lines.append(entry.extinf)
        lines.extend(entry.directives)
        lines.append(entry.url)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def check_playlists():
    candidates = []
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

    available = []
    for entry in candidates:
        if _stream_is_available(entry.url):
            available.append(entry)
        else:
            print(f"Unavailable stream: {entry.url}")

    if not available:
        print("No enabled, reachable streams found; existing output was left unchanged.")
        return 0

    with open(OUTPUT_FILE, "w", encoding="utf-8") as output:
        output.write(_render_playlist(available))
    print(f"Wrote {len(available)} reachable streams to {OUTPUT_FILE}")
    return len(available)


if __name__ == "__main__":
    check_playlists()
