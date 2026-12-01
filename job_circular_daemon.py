import logging
import random
import time
import schedule
from config import (
    DB_PATH,
    DIGEST_DIR,
    DIGEST_TIMES,
    FEED_STAGGER_MAX_SECONDS,
    FEED_STAGGER_MIN_SECONDS,
    LOG_PATH,
    POLL_INTERVAL_MINUTES,
    TARGET_FEEDS,
)
from db import init_db, insert_circular, is_seen, record_source
from extractor import extract_circular_details
from fetcher import extract_circular_candidates, fetch_html
from notifier import write_scheduled_digest

LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_PATH, encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("openai").setLevel(logging.WARNING)

logger = logging.getLogger("gov_agent.daemon")

# Set to True if you want to keep private/garments circulars alongside government & autonomous ones
INCLUDE_PRIVATE_CIRCULARS = False
MIN_CONFIDENCE = 0.55


def _is_accepted_circular(details: dict) -> bool:
    if not details.get("is_job_circular", False):
        return False
    if float(details.get("confidence", 0.0)) < MIN_CONFIDENCE:
        return False
    category = details.get("circular_category", "non_circular")
    if category == "non_circular":
        return False
    if category == "private_or_garments" and not INCLUDE_PRIVATE_CIRCULARS:
        return False
    return True


def poll_feeds() -> None:
    logger.info("============================================================")
    logger.info("Starting feed poll cycle across %d feeds...", len(TARGET_FEEDS))
    feed_items = list(TARGET_FEEDS.items())
    random.shuffle(feed_items)
    total_saved = 0

    for idx, (feed_key, feed_url) in enumerate(feed_items, 1):
        logger.info("------------------------------------------------------------")
        logger.info("[FEED %d/%d] Polling '%s' -> %s", idx, len(feed_items), feed_key, feed_url)
        try:
            html = fetch_html(feed_url, label=feed_key)
            candidates = extract_circular_candidates(feed_url, html)
            new_count = 0
            skipped_count = 0
            seen_count = 0

            for c_idx, cand in enumerate(candidates, 1):
                url = cand["url"]
                logger.info(
                    "[ITEM %d/%d in %s] Checking: %s",
                    c_idx,
                    len(candidates),
                    feed_key,
                    cand["title"][:70],
                )
                if is_seen(DB_PATH, url):
                    seen_count += 1
                    record_source(DB_PATH, url, feed_key)
                    logger.info("  -> [ALREADY IN DB] Linked feed '%s' and skipped LLM.", feed_key)
                    continue

                details = extract_circular_details(cand["title"], cand["snippet"], url)
                if not _is_accepted_circular(details):
                    skipped_count += 1
                    logger.info(
                        "  -> [REJECTED] category=%s, is_circular=%s, conf=%.2f | %s",
                        details.get("circular_category"),
                        details.get("is_job_circular"),
                        details.get("confidence", 0.0),
                        cand["title"][:65],
                    )
                    continue

                insert_circular(DB_PATH, details, feed_key)
                new_count += 1
                total_saved += 1
                logger.info(
                    "  -> [SAVED TO DB #%d] org=%s | deadline=%s | %s",
                    total_saved,
                    (details.get("organization") or "Unknown")[:40],
                    (details.get("deadline_text") or "Not specified")[:30],
                    url,
                )

            logger.info(
                "[FEED SUMMARY '%s'] candidates=%d | saved=%d | rejected=%d | already_seen=%d",
                feed_key,
                len(candidates),
                new_count,
                skipped_count,
                seen_count,
            )
        except Exception as exc:
            logger.error("[FEED ERROR '%s'] (%s): %s", feed_key, feed_url, exc)

        if idx < len(feed_items):
            pause = random.uniform(FEED_STAGGER_MIN_SECONDS, FEED_STAGGER_MAX_SECONDS)
            logger.info("Pausing %.1fs before next feed...", pause)
            time.sleep(pause)

    logger.info("[POLL COMPLETE] Total newly saved circulars this cycle: %d", total_saved)


def run_digest() -> None:
    logger.info("[DIGEST CHECK] Checking pending circulars for Markdown digest...")
    try:
        out = write_scheduled_digest(DB_PATH, DIGEST_DIR)
        if out:
            logger.info("[DIGEST WRITTEN] %s", out)
        else:
            logger.info("[DIGEST SKIP] No pending circulars for scheduled digest.")
    except Exception as exc:
        logger.error("[DIGEST ERROR] %s", exc)


def main() -> None:
    init_db(DB_PATH)
    poll_feeds()
    run_digest()

    schedule.every(POLL_INTERVAL_MINUTES).minutes.do(poll_feeds)
    for hhmm in DIGEST_TIMES:
        schedule.every().day.at(hhmm).do(run_digest)

    logger.info("Daemon running. Poll interval: %d min | Digests: %s", POLL_INTERVAL_MINUTES, DIGEST_TIMES)
    while True:
        schedule.run_pending()
        time.sleep(30)


if __name__ == "__main__":
    main()
