import json
import os
import ssl
import sys
from datetime import datetime, timezone, timedelta

import certifi
import feedparser
from dateutil import parser as dateutil_parser

# Use certifi's CA bundle so feedparser can verify TLS certs on systems
# (e.g. fresh macOS Python installs) that lack a configured cert store.
# feedparser builds its own urllib opener with HTTPSHandler(), which falls
# back to ssl._create_default_https_context(); override that to use certifi.
ssl._create_default_https_context = lambda: ssl.create_default_context(
    cafile=certifi.where()
)

FEEDS_FILE = os.path.join(os.path.dirname(__file__), "feeds.txt")


def load_feeds(path=FEEDS_FILE):
    """Read the source list from feeds.txt.

    Each non-blank, non-comment line is  Name | https://feed-url.
    Lines starting with # and blank lines are ignored.
    """
    if not os.path.exists(path):
        raise SystemExit(f"Feed list not found: {path}")

    feeds = []
    with open(path, encoding="utf-8") as fh:
        for lineno, raw in enumerate(fh, 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if "|" not in line:
                print(
                    f"Skipping malformed feeds.txt line {lineno} "
                    f"(expected 'Name | URL'): {line}",
                    file=sys.stderr,
                )
                continue
            name, url = (part.strip() for part in line.split("|", 1))
            if name and url:
                feeds.append({"name": name, "url": url})

    if not feeds:
        raise SystemExit(f"No usable feeds in {path}.")
    return feeds


def fetch_recent(hours=24):
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    items = []

    for feed_info in load_feeds():
        try:
            feed = feedparser.parse(feed_info["url"])
            for entry in feed.entries:
                try:
                    pub_str = entry.get("published", entry.get("updated", ""))
                    if not pub_str:
                        continue
                    published = dateutil_parser.parse(pub_str)
                    if published.tzinfo is None:
                        published = published.replace(tzinfo=timezone.utc)
                    if published < cutoff:
                        continue
                    items.append({
                        "source": feed_info["name"],
                        "title": entry.get("title", "").strip(),
                        "link": entry.get("link", ""),
                        "summary": entry.get("summary", "")[:600].strip(),
                        "published": published.isoformat(),
                    })
                except Exception:
                    continue
        except Exception as e:
            print(f"Error fetching {feed_info['name']}: {e}", flush=True)

    return items

if __name__ == "__main__":
    items = fetch_recent()
    print(json.dumps(items, indent=2))
