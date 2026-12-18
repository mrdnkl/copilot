import requests
from datetime import datetime

API_URL = "https://api.ppv.st/api/streams"
OUTPUT = "ppv_events.m3u"

HEADERS = {
    "User-Agent": "Mozilla/5.0"
}


def get_data():
    try:
        r = requests.get(API_URL, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            print("API error:", r.status_code)
            return None
        return r.json()
    except Exception as e:
        print("request error:", e)
        return None


def get_logo(stream):
    """
    API Logo/Image field within is dynamic/variable，Automatically try a few common fields here
    """
    return (
        stream.get("logo")
        or stream.get("poster")
        or stream.get("image")
        or stream.get("thumbnail")
        or ""
    )


def build_m3u(data):
    lines = ["#EXTM3U"]
    total = 0

    for cat in data.get("streams", []):
        category = cat.get("category", "PPV")

        for s in cat.get("streams", []):
            name = s.get("name", "Unnamed")
            iframe = s.get("iframe")
            logo = get_logo(s)

            if not iframe:
                continue

            total += 1

            # Logo/Image EXTINF
            if logo:
                extinf = f'#EXTINF:-1 tvg-logo="{logo}" group-title="{category}",{name}'
            else:
                extinf = f'#EXTINF:-1 group-title="{category}",{name}'

            lines.append(extinf)
            lines.append(iframe)

    print(f"Main Channel: {total}")
    return "\n".join(lines)


def main():
    print("PPV IFRAME M3U Generated")
    print(datetime.now())

    data = get_data()
    if not data:
        print("Failed to fetch")
        return

    m3u = build_m3u(data)

    with open(OUTPUT, "w", encoding="utf-8") as f:
        f.write(m3u)

    print("Saved:", OUTPUT)


if __name__ == "__main__":
    main()
