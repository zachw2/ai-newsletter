"""Build a curated newsletter from recent RSS items and email it.

Pipeline: fetch_rss.fetch_recent() -> Claude (claude-opus-4-8) curates and
writes an HTML newsletter -> send via Gmail SMTP.

Usage:
    python build_newsletter.py              # dry run: write HTML to newsletters/, no email
    python build_newsletter.py --send       # also email it
    python build_newsletter.py --hours 48 --to me@example.com --send

Environment:
    ANTHROPIC_API_KEY     required (LLM curation)
    GMAIL_ADDRESS         required with --send (the sending account)
    GMAIL_APP_PASSWORD    required with --send (Google App Password, not your login password)
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import smtplib
import sys
from datetime import date
from email.message import EmailMessage

import anthropic
from dotenv import load_dotenv
from pydantic import BaseModel

from fetch_rss import fetch_recent

# Load credentials from a local .env (ANTHROPIC_API_KEY, GMAIL_*) if present.
# Existing environment variables take precedence over the file.
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

MODEL = "claude-opus-4-8"
DEFAULT_RECIPIENT = "zachlwei@gmail.com"
NEWSLETTER_DIR = os.path.join(os.path.dirname(__file__), "newsletters")

# Stable across runs -> good prompt-cache prefix. Per-run data (the articles,
# today's date) goes in the user turn, after this cached block.
SYSTEM_PROMPT = """You are the editor of a daily newsletter covering AI, software \
engineering, startups, and tech business. You receive a JSON array of articles \
pulled from RSS feeds in the last 24 hours and turn them into a tight, scannable \
email a busy technical reader would actually enjoy.

Editorial rules:
- Curate hard. Drop duplicates, pure job posts, low-signal items, and anything \
off-topic. Quality over completeness — it is fine to omit most of the input.
- Lead with ONE top story: the single most consequential item, with 1-2 sentences \
of why it matters.
- Group the rest into a few themed sections (e.g. "AI & Models", "Startups & \
Funding", "Engineering", "Policy & The Web"). Use only sections you have strong \
items for. Order sections by interest.
- Each item: a linked headline plus a write-up that fits the substance. Default \
to one punchy sentence; expand to a short paragraph (2-4 sentences) when the item \
genuinely has more worth saying — context, what's new, why it matters, a notable \
detail or number. Let the amount of real information set the length: never pad a \
thin item to paragraph length, and never compress a meaty one into a single line. \
Attribute the source. No fluff, no hype, no emoji-spam (occasional section emoji is fine).
- Close with a one-line footer summarizing source counts / a quiet-day note.

Output format:
- Produce a complete, self-contained HTML email body (a single <div>, no <html>/ \
<head>). Use inline CSS only (email clients strip <style>). Keep it clean and \
readable on mobile: system font stack, max-width ~640px, generous line-height, \
links in a single accent color. Do not include tracking pixels or external CSS.
- The subject line should include the date and a short teaser of the top story."""


class Newsletter(BaseModel):
    subject: str
    html_body: str


def _clean(text: str, limit: int = 400) -> str:
    """Strip HTML tags and unescape entities from a feed summary."""
    text = re.sub(r"<[^>]+>", "", text or "")
    return html.unescape(text).strip()[:limit]


def _items_payload(items: list[dict]) -> list[dict]:
    """Trim feed items to the fields the model needs, cleaning summaries."""
    return [
        {
            "source": it["source"],
            "title": it["title"],
            "link": it["link"],
            "summary": _clean(it["summary"]),
            "published": it["published"],
        }
        for it in items
    ]


def curate(items: list[dict], on: date) -> Newsletter:
    """Ask Claude to curate the items and write the newsletter."""
    client = anthropic.Anthropic()
    payload = _items_payload(items)

    response = client.messages.parse(
        model=MODEL,
        max_tokens=16000,
        thinking={"type": "adaptive"},
        output_config={"effort": "high"},
        system=[{
            "type": "text",
            "text": SYSTEM_PROMPT,
            "cache_control": {"type": "ephemeral"},
        }],
        messages=[{
            "role": "user",
            "content": (
                f"Today is {on:%A, %B %-d, %Y}. Here are {len(payload)} articles "
                f"from the last 24 hours as JSON:\n\n"
                f"{json.dumps(payload, ensure_ascii=False)}\n\n"
                "Curate and write today's newsletter."
            ),
        }],
        output_format=Newsletter,
    )
    usage = response.usage
    print(
        f"Claude usage: input={usage.input_tokens} "
        f"cache_read={usage.cache_read_input_tokens} "
        f"output={usage.output_tokens}",
        file=sys.stderr,
    )
    return response.parsed_output


def send_email(subject: str, html_body: str, recipient: str) -> None:
    """Send the newsletter as an HTML email via Gmail SMTP."""
    sender = os.environ.get("GMAIL_ADDRESS")
    password = os.environ.get("GMAIL_APP_PASSWORD")
    if not sender or not password:
        raise SystemExit(
            "GMAIL_ADDRESS and GMAIL_APP_PASSWORD must be set to send email."
        )

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient
    msg.set_content(
        "This newsletter is best viewed in an HTML-capable email client."
    )
    msg.add_alternative(html_body, subtype="html")

    with smtplib.SMTP("smtp.gmail.com", 587) as server:
        server.starttls()
        server.login(sender, password)
        server.send_message(msg)
    print(f"Sent '{subject}' to {recipient}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Build and send the daily newsletter.")
    ap.add_argument("--hours", type=int, default=24, help="Look-back window (default 24)")
    ap.add_argument("--to", default=DEFAULT_RECIPIENT, help="Recipient email")
    ap.add_argument("--send", action="store_true", help="Actually send the email")
    args = ap.parse_args()

    # Fail fast on missing credentials, before fetching feeds.
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("ANTHROPIC_API_KEY is not set (needed for LLM curation).")
    if args.send and not (os.environ.get("GMAIL_ADDRESS") and os.environ.get("GMAIL_APP_PASSWORD")):
        raise SystemExit("--send requires GMAIL_ADDRESS and GMAIL_APP_PASSWORD to be set.")

    today = date.today()
    items = fetch_recent(hours=args.hours)
    if not items:
        print("No items in the look-back window; nothing to send.", file=sys.stderr)
        return
    print(f"Fetched {len(items)} items.", file=sys.stderr)

    newsletter = curate(items, today)

    os.makedirs(NEWSLETTER_DIR, exist_ok=True)
    out_path = os.path.join(NEWSLETTER_DIR, f"{today:%Y-%m-%d}.html")
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(newsletter.html_body)
    print(f"Subject: {newsletter.subject}")
    print(f"Wrote {out_path}")

    if args.send:
        send_email(newsletter.subject, newsletter.html_body, args.to)
    else:
        print("Dry run — re-run with --send to email it.", file=sys.stderr)


if __name__ == "__main__":
    main()
