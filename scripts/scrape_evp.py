"""Download the English Vocabulary Profile (British English) for personal study.

The EVP terms permit downloading material for personal, non-commercial research
and teaching, provided no copyright notice is removed. This script honours both
conditions:

- it writes a `.NOTICE.txt` beside the data with the source and the copyright,
- it keeps `source` and `source_ref` on every row once imported,
- and it asks you to keep the result personal: do not publish it or commit it.

The EVP site is a Bubble single-page app, so the rows are rendered by JavaScript
and plain HTTP returns an empty shell. A real browser is therefore required. The
list uses infinite scroll: it starts at 20 rows and appends more as you scroll.

Usage:

    # quick check: first 200 rows only
    python scripts/scrape_evp.py --limit 200 --headed

    # the whole list
    python scripts/scrape_evp.py

    # then load it into the trainer
    python scripts/import_wordlist.py --file data/vocabulary/evp-british.csv \
      --source "EVP Online" --source-ref "https://englishprofile.org"

Requirements: `pip install playwright`, plus Chrome (the default) or a Playwright
Chromium build. Uses one browser tab and sequential scrolls on purpose: the site
is small and there is no reason to hammer it.
"""

from __future__ import annotations

import argparse
import csv
import random
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = REPO_ROOT / "data" / "vocabulary" / "evp-british.csv"
URL = "https://englishprofile.org/?menu=evp-online"
LEVELS = {"A1", "A2", "B1", "B2", "C1", "C2"}
PARTS_OF_SPEECH = {
    "adjective", "adverb", "auxiliary verb", "conjunction", "determiner",
    "exclamation", "modal verb", "noun", "number", "phrasal verb", "phrase",
    "preposition", "pronoun", "verb", "prefix", "suffix",
}
NOTICE = """\
English Vocabulary Profile (EVP) - {variant} English
Downloaded {date} from {url}

Source: English Vocabulary Profile Online, English Profile.
Copyright Cambridge University Press & Assessment.

The EVP terms permit downloading, viewing and printing this material for
personal, non-commercial research and teaching purposes, or for internal
circulation within your organisation, provided that no trademark, copyright or
other proprietary notice is removed. Those conditions apply to this file:

- keep this notice with the data;
- do not redistribute it, publish it, or commit it to a public repository;
- do not use it commercially.

The importer records this provenance in the `source` and `source_ref` columns of
every vocabulary entry.
"""


def _extract_script(batch_size: int) -> str:
    """JavaScript that reads one batch of rendered rows from the results list."""

    return """
    (batchSize) => {
      const groups = Array.from(document.querySelectorAll('.bubble-rg'));
      const rg = groups.reduce((a, b) => (a.children.length >= b.children.length ? a : b), groups[0]);
      if (!rg) return { total: 0, rows: [] };
      const items = Array.from(rg.children);
      const start = window.__evpOffset || 0;
      const slice = items.slice(start, start + batchSize);
      const rows = slice.map((item) => {
        const texts = [];
        item.querySelectorAll('div, span, p').forEach((el) => {
          if (el.children.length === 0) {
            const text = (el.textContent || '').trim();
            if (text) texts.push(text);
          }
        });
        return texts;
      });
      return { total: items.length, offset: start, rows };
    }
    """


def parse_row(texts: list[str]) -> dict[str, str] | None:
    """Turn one row's text fragments into a vocabulary record.

    A row is: base word, guideword, level, part of speech, and optionally a
    topic. The level is the anchor: anything before it is the headword and its
    guideword, anything after is the part of speech and the topic.
    """

    cleaned: list[str] = []
    for text in texts:
        value = text.strip()
        # The details button renders an empty placeholder; drop noise.
        if not value or value in cleaned:
            continue
        cleaned.append(value)

    level_index = next(
        (index for index, value in enumerate(cleaned) if value in LEVELS), None
    )
    if level_index is None or level_index == 0:
        return None

    word = cleaned[0]
    guideword = cleaned[1] if level_index >= 2 else ""
    level = cleaned[level_index]
    tail = cleaned[level_index + 1 :]
    pos = ""
    topic = ""
    for value in tail:
        lowered = value.lower()
        if not pos and lowered in PARTS_OF_SPEECH:
            pos = lowered
        elif not topic:
            topic = value
    if not word or not level:
        return None
    return {
        "word": word,
        "level": level,
        "pos": pos,
        "guideword": guideword,
        "topic": topic,
    }


class Scraper:
    def __init__(self, *, headed: bool, channel: str | None, variant: str) -> None:
        self.headed = headed
        self.channel = channel
        self.variant = variant

    def __enter__(self):
        from playwright.sync_api import sync_playwright

        self._playwright = sync_playwright().start()
        launch_args = {"headless": not self.headed}
        if self.channel:
            launch_args["channel"] = self.channel
        self._browser = self._playwright.chromium.launch(**launch_args)
        self._context = self._browser.new_context(
            user_agent=(
                "Mozilla/5.0 (personal-study vocabulary download; "
                "single user, sequential requests)"
            ),
            viewport={"width": 1400, "height": 1000},
        )
        self.page = self._context.new_page()
        return self

    def __exit__(self, *exc_info):
        for closer in (self._context, self._browser):
            try:
                closer.close()
            except Exception:
                pass
        self._playwright.stop()

    def open(self) -> None:
        self.page.goto(URL, wait_until="domcontentloaded", timeout=90_000)
        self.page.wait_for_selector(".bubble-rg", timeout=90_000)
        # Wait for a real row, not just the container.
        self.page.wait_for_function(
            """() => {
                 const groups = Array.from(document.querySelectorAll('.bubble-rg'));
                 const rg = groups.reduce((a, b) => (a.children.length >= b.children.length ? a : b), groups[0]);
                 return rg && rg.children.length > 5;
               }""",
            timeout=90_000,
        )

    def select_variant(self) -> None:
        """Make sure the British/American toggle is the one requested."""

        label = "British English" if self.variant == "british" else "American English"
        try:
            element = self.page.get_by_text(label, exact=True).first
            element.click(timeout=5_000)
            self.page.wait_for_timeout(1_500)
        except Exception:
            # The toggle may already be in the requested position; that is fine.
            print(f"  (could not click '{label}'; assuming it is already selected)")

    def set_display_all(self) -> None:
        applied = self.page.evaluate(
            """() => {
                 const selects = Array.from(document.querySelectorAll('select'));
                 const display = selects.find((s) =>
                   Array.from(s.options).some((o) => (o.textContent || '').trim() === 'All')
                 );
                 if (!display) return false;
                 const option = Array.from(display.options).find(
                   (o) => (o.textContent || '').trim() === 'All'
                 );
                 display.value = option.value;
                 display.dispatchEvent(new Event('change', { bubbles: true }));
                 return true;
               }"""
        )
        if not applied:
            print("  (display selector not found; the list will load as you scroll)")
        self.page.wait_for_timeout(2_000)
        try:
            self.page.get_by_role("button", name="Search", exact=True).click(timeout=5_000)
            self.page.wait_for_timeout(2_000)
        except Exception:
            pass

    def count_rows(self) -> int:
        return int(
            self.page.evaluate(
                """() => {
                     const groups = Array.from(document.querySelectorAll('.bubble-rg'));
                     if (!groups.length) return 0;
                     const rg = groups.reduce((a, b) => (a.children.length >= b.children.length ? a : b));
                     return rg.children.length;
                   }"""
            )
        )

    def total_rows(self) -> int:
        text = self.page.inner_text("body")
        marker = "of "
        for line in text.splitlines():
            if line.strip().startswith("Results:"):
                tail = line.split(marker)[-1].replace(",", "").strip()
                digits = "".join(character for character in tail if character.isdigit())
                if digits:
                    return int(digits)
        return 0

    def scroll_all(self, *, delay: float, limit: int | None) -> int:
        """Scroll to the bottom until the list stops growing."""

        total = self.total_rows()
        target = min(total, limit) if limit else total
        print(f"  site reports {total} rows; target {target}")

        stalls = 0
        previous = 0
        while True:
            count = self.count_rows()
            if count >= target and target:
                print(f"  reached {count} rows")
                return count
            if count == previous:
                stalls += 1
            else:
                stalls = 0
                previous = count
                if count % 1000 < 100:
                    print(f"  loaded {count} rows…")
            # Give up only after many consecutive scrolls add nothing.
            if stalls >= 12:
                print(f"  stopped at {count} rows after {stalls} idle scrolls")
                return count
            self.page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            self.page.wait_for_timeout(int(delay * 1000) + random.randint(0, 400))

    def extract(self, *, count: int, batch_size: int = 1500) -> list[dict[str, str]]:
        rows: list[dict[str, str]] = []
        script = _extract_script(batch_size)
        offset = 0
        while offset < count:
            self.page.evaluate("(value) => { window.__evpOffset = value; }", offset)
            payload = self.page.evaluate(script, batch_size)
            batch = payload.get("rows") or []
            if not batch:
                break
            for texts in batch:
                parsed = parse_row(texts)
                if parsed:
                    rows.append(parsed)
            offset += len(batch)
            print(f"  extracted {offset} rows")
        return rows


def dedupe(rows: list[dict[str, str]]) -> tuple[list[dict[str, str]], int]:
    """Drop repeated rows.

    The site's virtualised list renders some items more than once as it loads, so
    the same sense can arrive two or three times. Two rows are the same sense
    when word, level, part of speech, guideword and topic all match; anything
    that differs is a genuinely different sense and is kept.
    """

    seen: set[tuple[str, str, str, str, str]] = set()
    unique: list[dict[str, str]] = []
    for row in rows:
        key = (
            row["word"],
            row["level"],
            row["pos"],
            row["guideword"],
            row["topic"],
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(row)
    return unique, len(rows) - len(unique)


def write_output(path: Path, rows: list[dict[str, str]], *, variant: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["word", "level", "pos", "guideword", "topic"]
        )
        writer.writeheader()
        writer.writerows(rows)

    notice = path.with_suffix(".NOTICE.txt")
    notice.write_text(
        NOTICE.format(
            variant="British" if variant == "british" else "American",
            date=time.strftime("%Y-%m-%d"),
            url=URL,
        ),
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--variant", choices=["british", "american"], default="british"
    )
    parser.add_argument(
        "--limit", type=int, default=None, help="Stop after N rows (for a quick test)"
    )
    parser.add_argument(
        "--delay", type=float, default=1.2, help="Seconds between scrolls"
    )
    parser.add_argument("--headed", action="store_true", help="Show the browser")
    parser.add_argument(
        "--channel",
        default="chrome",
        help="Playwright browser channel: chrome (system Chrome) or empty for bundled",
    )
    args = parser.parse_args(argv)

    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
    except ImportError:
        print(
            "Playwright is not installed.\n"
            "  .venv/bin/pip install playwright\n"
            "Chrome is used by default, so no browser download is needed.",
            file=sys.stderr,
        )
        return 2

    print(f"Opening {URL}")
    with Scraper(
        headed=args.headed, channel=args.channel or None, variant=args.variant
    ) as scraper:
        scraper.open()
        scraper.select_variant()
        scraper.set_display_all()
        count = scraper.scroll_all(delay=args.delay, limit=args.limit)
        rows = scraper.extract(count=count)

    if not rows:
        print(
            "No rows were extracted. The site layout may have changed; run with "
            "--headed --limit 20 to inspect it.",
            file=sys.stderr,
        )
        return 1

    rows, duplicates = dedupe(rows)
    if duplicates:
        print(f"  dropped {duplicates} duplicated row(s) from the render")

    write_output(args.output, rows, variant=args.variant)

    by_level: dict[str, int] = {}
    for row in rows:
        by_level[row["level"]] = by_level.get(row["level"], 0) + 1
    print(f"\nWrote {len(rows)} entries to {args.output}")
    print("  by level:", dict(sorted(by_level.items())))
    print(f"  notice: {args.output.with_suffix('.NOTICE.txt')}")
    print(
        "\nPersonal, non-commercial use only. Keep the notice with the data and do "
        "not commit the file to a public repository."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
