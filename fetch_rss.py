import json
import ssl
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

FEEDS = [
    # AI / Research
    {"name": "Anthropic Blog", "url": "https://www.anthropic.com/rss.xml"},
    {"name": "OpenAI Blog", "url": "https://openai.com/blog/rss.xml"},
    {"name": "Google DeepMind Blog", "url": "https://deepmind.google/blog/rss.xml"},
    {"name": "Ahead of AI (Raschka)", "url": "https://magazine.sebastianraschka.com/feed"},
    {"name": "The Batch (deeplearning.ai)", "url": "https://www.deeplearning.ai/the-batch/feed/"},
    {"name": "Interconnects (Lambert)", "url": "https://www.interconnects.ai/feed"},
    {"name": "Simon Willison", "url": "https://simonwillison.net/atom/everything/"},
    # Dev / Software
    {"name": "Hacker News", "url": "https://news.ycombinator.com/rss"},
    {"name": "The Pragmatic Engineer", "url": "https://newsletter.pragmaticengineer.com/feed"},
    {"name": "ByteByteGo", "url": "https://blog.bytebytego.com/feed"},
    # Startups / Business
    {"name": "TechCrunch Startups", "url": "https://techcrunch.com/category/startups/feed/"},
    {"name": "Stratechery", "url": "https://stratechery.com/feed/"},
    {"name": "YC Blog", "url": "https://www.ycombinator.com/blog/rss.xml"},
]

def fetch_recent(hours=24):
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    items = []

    for feed_info in FEEDS:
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
