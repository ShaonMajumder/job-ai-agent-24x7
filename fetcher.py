import logging
import random
import re
import time
from urllib.parse import urljoin, urlparse
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup
from config import (
    BACKOFF_FACTOR,
    JITTER_MAX_SECONDS,
    JITTER_MIN_SECONDS,
    MAX_RETRIES,
    PROXY_URL,
    REQUEST_TIMEOUT,
    RETRY_STATUS_CODES,
    USER_AGENTS,
)

logger = logging.getLogger("gov_agent.fetcher")

NON_CIRCULAR_PATHS = {
    "/",
    "/smart-search",
    "/saved-jobs",
    "/age-calculator",
    "/gpa-calculator",
    "/photo-resizer",
    "/cv-builder",
    "/cover-letter",
    "/application-form",
    "/contact",
    "/contact-us",
    "/about",
    "/about-us",
    "/privacy-policy",
    "/terms-and-conditions",
    "/disclaimer",
    "/faq",
    "/login",
    "/register",
    "/bookmark",
    "/bookmarks",
}

NON_CIRCULAR_PREFIXES = (
    "/category",
    "/tag",
    "/page",
    "/author",
    "/edu",
    "/deadline",
    "/published",
    "/tool",
    "/tools",
)

NON_CIRCULAR_TITLE_PATTERNS = [
    r"\bচাকরি খুঁজুন\b",
    r"\bচাকরি ট্র্যাকার\b",
    r"\bবয়স ক্যালকুলেটর\b",
    r"\b(gpa|cgpa)\s*(ও|and)?\s*(cgpa|gpa)?\s*ক্যালকুলেটর\b",
    r"\bছবি ও স্বাক্ষর রিসাইজার\b",
    r"\bসিভি বিল্ডার\b",
    r"\bকভার লেটার ও আবেদনপত্র\b",
    r"\bসরকারি চাকরির আবেদন ফরম\b",
    r"\b(age|gpa|cgpa)\s*calculator\b",
    r"\bphoto\s*(and|&)\s*signature\s*resizer\b",
    r"\bcv\s*builder\b",
    r"\bcover\s*letter\b",
    r"\bapplication\s*form\b",
    r"\bsaved\s*jobs?\b",
    r"\bsmart\s*search\b",
]

CIRCULAR_SIGNALS = [
    r"নিয়োগ\s*বিজ্ঞপ্তি",
    r"চাকরির\s*বিজ্ঞপ্তি",
    r"job\s*circular",
    r"recruitment",
    r"আবেদনের\s*শেষ\s*তারিখ",
    r"শেষ\s*তারিখ",
    r"deadline",
    r"পদ\s*সংখ্যা",
    r"বেতন\s*স্কেল",
    r"শিক্ষাগত\s*যোগ্যতা",
    r"teletalk",
    r"alljobs",
    r"মন্ত্রণালয়",
    r"অধিদপ্তর",
    r"ব্যাংক",
    r"প্রকৌশলী",
    r"সহকারী",
    r"অফিসার",
    r"কর্মকর্তা",
]


def _build_session() -> requests.Session:
    session = requests.Session()
    retry = Retry(
        total=MAX_RETRIES,
        connect=MAX_RETRIES,
        read=MAX_RETRIES,
        status=MAX_RETRIES,
        backoff_factor=BACKOFF_FACTOR,
        status_forcelist=RETRY_STATUS_CODES,
        allowed_methods=frozenset(["GET", "HEAD"]),
        respect_retry_after_header=True,
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry, pool_connections=4, pool_maxsize=4)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    if PROXY_URL:
        session.proxies.update({"http": PROXY_URL, "https": PROXY_URL})
    return session


_SESSION = _build_session()


def polite_delay(min_sec: float = JITTER_MIN_SECONDS, max_sec: float = JITTER_MAX_SECONDS) -> None:
    delay = random.uniform(min_sec, max_sec)
    logger.info("Polite sleep: %.1fs before next request", delay)
    time.sleep(delay)


def fetch_html(url: str, retries: int = MAX_RETRIES, label: str = "feed") -> str:
    last_err = None
    for attempt in range(retries + 1):
        ua = random.choice(USER_AGENTS)
        short_ua = ua.split(")")[0] + ")" if ")" in ua else ua[:45]
        headers = {
            "User-Agent": ua,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9,bn;q=0.8",
            "Connection": "keep-alive",
        }
        try:
            logger.info("[HTTP GET] (%s, attempt %d/%d) %s | UA: %s", label, attempt + 1, retries + 1, url, short_ua)
            t0 = time.perf_counter()
            resp = _SESSION.get(url, headers=headers, timeout=REQUEST_TIMEOUT)
            elapsed = time.perf_counter() - t0
            if resp.status_code == 429:
                retry_after = resp.headers.get("Retry-After")
                wait_sec = float(retry_after) if retry_after and retry_after.isdigit() else (2 ** (attempt + 1)) + random.uniform(1.0, 3.0)
                logger.warning("[RATE LIMIT 429] %s -> backing off %.1fs", url, min(wait_sec, 60.0))
                time.sleep(min(wait_sec, 60.0))
                raise requests.HTTPError(f"HTTP 429 rate limited on {url}", response=resp)
            if resp.status_code in (403, 406, 503) and attempt < retries:
                backoff = (2 ** (attempt + 1)) + random.uniform(1.0, 3.5)
                logger.warning("[HTTP %d] %s -> backing off %.1fs", resp.status_code, url, backoff)
                time.sleep(backoff)
                raise requests.HTTPError(f"HTTP {resp.status_code} on {url}", response=resp)
            resp.raise_for_status()
            logger.info("[HTTP %d] OK in %.2fs (%d bytes) <- %s", resp.status_code, elapsed, len(resp.text), url)
            polite_delay()
            return resp.text
        except requests.RequestException as exc:
            last_err = exc
            if attempt < retries:
                sleep_for = (BACKOFF_FACTOR * (2 ** attempt)) + random.uniform(0.5, 2.5)
                logger.warning("[HTTP ERR] %s (attempt %d/%d): %s -> retry in %.1fs", url, attempt + 1, retries + 1, exc, min(sleep_for, 45.0))
                time.sleep(min(sleep_for, 45.0))
    raise RuntimeError(f"Failed to fetch {url}: {last_err}")


def _is_inside_chrome(tag) -> bool:
    return tag.find_parent(["header", "nav", "footer", "aside"]) is not None


def _matches_any(text: str, patterns: list[str]) -> bool:
    low = text.lower()
    return any(re.search(pat, low, flags=re.IGNORECASE) for pat in patterns)


def _looks_like_circular(title: str, context_text: str, path: str) -> tuple[bool, str]:
    combined = f"{title} {context_text}".strip()
    if _matches_any(title, NON_CIRCULAR_TITLE_PATTERNS):
        return False, "matched non-circular title pattern"
    if path in NON_CIRCULAR_PATHS or any(path.startswith(p) for p in NON_CIRCULAR_PREFIXES):
        return False, f"blocked path/prefix ({path})"

    has_signal = _matches_any(combined, CIRCULAR_SIGNALS)
    has_date_or_year = bool(re.search(r"(202[4-9]|২০২[৪-৯]|তারিখ|deadline|apply|আবেদন)", combined, flags=re.IGNORECASE))
    slug_has_job_hint = bool(re.search(r"(job|circular|niyog|recruitment|vacancy|officer|engineer|bank|ministry)", path, flags=re.IGNORECASE))

    if has_signal:
        return True, "matched circular signal"
    if has_date_or_year and len(title) >= 18:
        return True, "matched date/apply signal + descriptive title"
    if slug_has_job_hint:
        return True, "matched job keyword in URL slug"
    return False, "no circular signal/date/slug match"


def _find_best_container(a_tag):
    curr = a_tag.parent
    best = None
    for _ in range(5):
        if curr is None or curr.name in ("body", "html", "[document]"):
            break
        if curr.name == "article" or curr.has_attr("data-post-id"):
            return curr
        text_len = len(" ".join(curr.get_text(" ", strip=True).split()))
        if 40 <= text_len <= 2000:
            best = curr
            if curr.name in ("li", "tr"):
                break
        curr = curr.parent
    return best or a_tag.parent


def extract_circular_candidates(feed_url: str, html: str) -> list[dict]:
    logger.info("[PARSE START] Scanning HTML for circular candidates from %s", feed_url)
    soup = BeautifulSoup(html, "html.parser")
    base_host = urlparse(feed_url).netloc
    seen_urls = set()
    items = []
    skipped_chrome = 0
    skipped_filter = 0

    main_root = soup.find("main") or soup.find(id="main") or soup.body or soup
    all_links = main_root.find_all("a", href=True)

    for a in all_links:
        if _is_inside_chrome(a):
            skipped_chrome += 1
            continue

        href = urljoin(feed_url, a["href"].strip())
        parsed = urlparse(href)
        if parsed.netloc != base_host or parsed.query or parsed.fragment:
            continue

        path = parsed.path.rstrip("/") or "/"
        if path in NON_CIRCULAR_PATHS or any(path.startswith(p) for p in NON_CIRCULAR_PREFIXES):
            skipped_filter += 1
            continue

        if href in seen_urls:
            continue

        title = " ".join(a.get_text(" ", strip=True).split())
        if len(title) < 14:
            continue

        container = _find_best_container(a)
        context_text = " ".join(container.get_text(" ", strip=True).split()) if container else title
        if len(context_text) > 5000:
            skipped_filter += 1
            continue

        ok, reason = _looks_like_circular(title, context_text, path)
        if not ok:
            skipped_filter += 1
            logger.debug("[PARSE SKIP] %s (%s) -> %s", title[:60], href, reason)
            continue

        seen_urls.add(href)
        items.append({"url": href, "title": title, "snippet": context_text[:1500]})

    logger.info(
        "[PARSE DONE] %d total links in main -> %d candidates kept, %d chrome links skipped, %d non-circular/filtered skipped.",
        len(all_links),
        len(items),
        skipped_chrome,
        skipped_filter,
    )
    for idx, it in enumerate(items, 1):
        logger.info("  Candidate #%d: %s | %s", idx, it["title"][:80], it["url"])
    return items
