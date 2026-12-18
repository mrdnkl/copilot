from datetime import datetime, timedelta, timezone
import json
import os
import re
import requests

JSON_SOURCE_URL = "https://api.wdtv.app/api/free/events"
M3U_SOURCE_URL = "https://api.wdtv.app/v/libre/M2YbB3dBnKNP.m3u"

JSON_OUTPUT_FILE = "Sports_data_wdtv.json"
M3U_OUTPUT_FILE = "Sports_data_wdtv.m3u"

OWNER_NAME = "Murid Nakal"
TELEGRAM_LINK = "#"

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Cache-Control": "no-cache",
    "Referer": "https://wdtv.app/", 
}


def check_stream_url(url: str):
    try:
        with requests.get(
            url,
            headers=HEADERS,
            timeout=15,
            stream=True,
            allow_redirects=True,
        ) as resp:
            final_url = resp.url
            resp.raise_for_status()
            content_type = resp.headers.get("Content-Type", "").lower()
            preview = resp.raw.read(8192, decode_content=True)

        has_iframe = re.search(rb"<\\s*iframe\\b", preview, re.IGNORECASE) is not None
        looks_like_html = (
            "text/html" in content_type
            or "application/xhtml+xml" in content_type
            or re.search(
                rb"<\\s*(?:!doctype\\s+html|html\\b|iframe\\b)",
                preview,
                re.IGNORECASE,
            ) is not None
        )
        if looks_like_html:
            if has_iframe:
                return False, "HTML page containing an iframe", final_url
            return False, "HTML page instead of a stream", final_url
        if not preview:
            return False, "empty response", final_url

        return True, "non-HTML response", final_url
    except requests.RequestException as exc:
        return False, str(exc), url


def build_from_m3u(id_time: str):
    resp = requests.get(M3U_SOURCE_URL, headers=HEADERS, timeout=25)
    resp.raise_for_status()
    lines = resp.text.splitlines()

    entries = []
    current_extinf = None
    extra_props = []

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#EXTINF:"):
            current_extinf = line
            extra_props = []
        elif line.startswith("#KODIPROP:") or line.startswith("#EXTVLCOPT:"):
            extra_props.append(line)
        elif not line.startswith("#") and current_extinf:
            entries.append((current_extinf, list(extra_props), line))
            current_extinf = None
            extra_props = []

    checked_entries = []
    for extinf, props, url in entries:
        is_stream, reason, final_url = check_stream_url(url)
        if is_stream:
            checked_entries.append((extinf, props, url))
        else:
            print(f"Skipping M3U URL {url}: {reason} (after redirects: {final_url})")

    entries = checked_entries
    if not entries:
        return None, 0

    out_lines = [
        "#EXTM3U",
        "# ==========================================",
        f"# Developed by: {OWNER_NAME}",
        f"# Telegram: {TELEGRAM_LINK}",
        f"# Last Updated: {id_time} (ID Time)",
        f"# Streams Count: {len(entries)}",
        "# ==========================================",
        "",
    ]

    for extinf, props, url in entries:
        out_lines.append(extinf)
        out_lines.extend(props)
        out_lines.append(url)
        out_lines.append("")

    return "\n".join(out_lines).strip() + "\n", len(entries)


def update_sports():
    id_now = datetime.now(timezone(timedelta(hours=7)))
    id_time = id_now.strftime("%Y-%m-%d %H:%M:%S")
    json_time = id_now.strftime("%I:%M:%S %p %d-%m-%Y")

    # 1. JSON PLAYLIST
    try:
        j_resp = requests.get(JSON_SOURCE_URL, headers=HEADERS, timeout=30)
        j_resp.raise_for_status()
        j_data = j_resp.json()

        if isinstance(j_data, dict):
            j_data["owner"] = OWNER_NAME
            j_data["telegram_channel"] = TELEGRAM_LINK
            j_data["last_update_time"] = json_time
        elif isinstance(j_data, list) and not j_data:
            raise ValueError("Source JSON list is empty.")

        with open(JSON_OUTPUT_FILE, "w", encoding="utf-8") as jf:
            json.dump(j_data, jf, indent=2, ensure_ascii=False)
        print(f"Updated {JSON_OUTPUT_FILE} at {id_time}")
    except Exception as e:
        print(f"Warning while updating {JSON_OUTPUT_FILE}: {e}")

    # 2. M3U PLAYLIST
    try:
        m3u_content, count = build_from_m3u(id_time)
        if not m3u_content or count == 0:
            print(f"No Sports stream entries found at {id_time}; keeping existing file if present.")
            if not os.path.exists(M3U_OUTPUT_FILE):
                header_only = [
                    "#EXTM3U",
                    "# ==========================================",
                    f"# Developed by: {OWNER_NAME}",
                    f"# Telegram: {TELEGRAM_LINK}",
                    f"# Last Updated: {id_time} (ID Time)",
                    "# Streams Count: 0",
                    "# ==========================================",
                    "",
                ]
                with open(M3U_OUTPUT_FILE, "w", encoding="utf-8") as mf:
                    mf.write("\n".join(header_only))
            return

        with open(M3U_OUTPUT_FILE, "w", encoding="utf-8") as mf:
            mf.write(m3u_content)

        print(f"Updated {M3U_OUTPUT_FILE} with {count} streams at {id_time}")
    except Exception as e:
        print(f"Warning while updating {M3U_OUTPUT_FILE}: {e}")


if __name__ == "__main__":
    update_sports()
