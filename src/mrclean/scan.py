"""Assisted scan: MRclean plans and records, you look.

Most people-search sites block automated searching (bot walls, JavaScript-only
search, CAPTCHAs). MRclean doesn't fight that. For every broker x search
variant it opens the search in your own browser, you say whether you're
listed, and MRclean records the answer and any listing URLs. A scan is
resumable: every answer is saved as you give it, and re-running picks up where
you stopped.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import quote, urlsplit

from mrclean.errors import MRcleanError
from mrclean.profile import Profile, SearchQuery
from mrclean.registry.schema import Broker, Category
from mrclean.store import Store


class Outcome(StrEnum):
    FOUND = "found"
    NOT_FOUND = "not_found"
    BLOCKED = "blocked"  # bot wall or CAPTCHA you couldn't or didn't want to pass
    GATED = "gated"  # wants an email, phone, account or payment before showing results
    SKIPPED = "skipped"


# Categories with a public lookup. Upstream/marketing/risk brokers have nothing to
# search; their opt-outs are sent blind.
SEARCHABLE = frozenset({Category.PEOPLE_SEARCH, Category.BACKGROUND_CHECK})


class ListingState(StrEnum):
    CONFIRMED = "confirmed"  # found and confirmed as you; removal not yet requested


def variant_key(q: SearchQuery) -> str:
    """Human-readable, stable key for a search variant (stored encrypted)."""
    name = " ".join(p for p in (q.first, q.middle, q.last) if p)
    place = ", ".join(p for p in (q.city, q.state) if p)
    return f"{name}, {place}"


@dataclass(frozen=True)
class CheckItem:
    broker: Broker
    query: SearchQuery

    @property
    def variant(self) -> str:
        return variant_key(self.query)

    @property
    def prefilled(self) -> bool:
        return bool(self.broker.search.url_template)

    def open_url(self) -> str:
        """The search pre-filled if the registry knows how, else its search page or site."""
        search = self.broker.search
        template = search.url_template
        if not template:
            return str(search.url or self.broker.url)
        values = {k: quote(str(v), safe="") for k, v in self.query.model_dump().items()}
        return template.format(**{k: values[k] for k in self.broker.search.inputs})


def plan(
    brokers: list[Broker], profile: Profile, done: set[tuple[str, str]] = frozenset()
) -> list[CheckItem]:
    """Every broker x variant not yet answered in this scan, in execution order.

    For a pre-filled search, variants that produce the same URL (for example a
    middle initial the broker's search ignores) are asked about only once.
    """
    variants = profile.search_variants()
    if not variants:
        raise MRcleanError("Your profile needs at least one name and one state to scan.")
    items: list[CheckItem] = []
    for broker in brokers:
        seen: set[str] = set()
        for q in variants:
            item = CheckItem(broker, q)
            if item.prefilled:
                url = item.open_url()
                if url in seen:
                    continue
                seen.add(url)
            if (broker.id, item.variant) not in done:
                items.append(item)
    return items


def open_scan(store: Store) -> tuple[int, set[tuple[str, str]]]:
    """Resume the latest unfinished scan, or start a new one. Returns (id, answered)."""
    row = store.conn.execute(
        "SELECT id FROM scan WHERE finished_at IS NULL ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if row:
        scan_id = row[0]
    else:
        with store.transaction() as conn:
            scan_id = conn.execute("INSERT INTO scan DEFAULT VALUES").lastrowid
    done = {
        (b, v)
        for b, v in store.conn.execute(
            "SELECT broker_id, variant FROM check_result WHERE scan_id = ?", (scan_id,)
        )
    }
    return scan_id, done


def validate_listing_url(broker: Broker, url: str) -> str:
    """Accept only an https URL on one of the broker's own domains (catches paste mistakes)."""
    url = url.strip()
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    domains = sorted(
        {
            (urlsplit(str(u)).hostname or "").lower().removeprefix("www.")
            for u in (broker.url, broker.search.url, broker.optout.url)
            if u
        }
    )
    if parts.scheme != "https" or not any(host == d or host.endswith("." + d) for d in domains):
        raise ValueError(f"expected an https link on {' or '.join(domains)}")
    return url


def record(
    store: Store, scan_id: int, item: CheckItem, outcome: Outcome, urls: list[str] = ()
) -> None:
    """Save one answer (and any listings) atomically; safe to call again for the same item."""
    if outcome is Outcome.FOUND and not urls:
        raise MRcleanError("A 'found' answer needs at least one listing URL.")
    with store.transaction() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO check_result (scan_id, broker_id, variant, outcome) "
            "VALUES (?, ?, ?, ?)",
            (scan_id, item.broker.id, item.variant, outcome.value),
        )
        for url in urls:
            existing = conn.execute("SELECT id FROM listing WHERE url = ?", (url,)).fetchone()
            if existing:
                conn.execute(
                    "UPDATE listing SET last_seen = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') "
                    "WHERE id = ?",
                    (existing[0],),
                )
                continue
            listing_id = conn.execute(
                "INSERT INTO listing (broker_id, url, state) VALUES (?, ?, ?)",
                (item.broker.id, url, ListingState.CONFIRMED.value),
            ).lastrowid
            conn.execute(
                "INSERT INTO listing_event (listing_id, from_state, to_state, note) "
                "VALUES (?, NULL, ?, 'found in assisted scan')",
                (listing_id, ListingState.CONFIRMED.value),
            )


def finish_scan(store: Store, scan_id: int) -> None:
    with store.transaction() as conn:
        conn.execute(
            "UPDATE scan SET finished_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?",
            (scan_id,),
        )


@dataclass(frozen=True)
class BrokerStatus:
    broker_id: str
    checked: int
    found: int
    blocked: int
    gated: int
    listings: int


def status(store: Store, brokers: list[Broker], scan_id: int | None = None) -> list[BrokerStatus]:
    """Per-broker coverage for a scan (default: the latest) plus all-time listing counts."""
    if scan_id is None:
        row = store.conn.execute("SELECT max(id) FROM scan").fetchone()
        scan_id = row[0] if row else None
    out = []
    for b in brokers:
        counts = dict.fromkeys(Outcome, 0)
        for (outcome,) in store.conn.execute(
            "SELECT outcome FROM check_result WHERE scan_id = ? AND broker_id = ?",
            (scan_id, b.id),
        ):
            counts[Outcome(outcome)] += 1
        (listings,) = store.conn.execute(
            "SELECT count(*) FROM listing WHERE broker_id = ?", (b.id,)
        ).fetchone()
        out.append(
            BrokerStatus(
                b.id,
                checked=sum(counts.values()),
                found=counts[Outcome.FOUND],
                blocked=counts[Outcome.BLOCKED],
                gated=counts[Outcome.GATED],
                listings=listings,
            )
        )
    return out
