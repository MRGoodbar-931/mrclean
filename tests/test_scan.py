"""Assisted scan: planning, recording, resume, and the interactive CLI flow."""

import builtins

import pytest

from mrclean import cli, scan
from mrclean.errors import MRcleanError
from mrclean.profile import Address, Name, Profile, save_profile
from mrclean.registry import load_registry
from mrclean.registry.schema import Broker
from mrclean.store import StaticKeyProvider, Store

# Fictional identity; never real data.
PROFILE = Profile(
    names=[Name(first="Jane", middle="Quinn", last="Public")],
    addresses=[Address(city="Spokane", state="WA", current=True)],
)


def _broker(**search) -> Broker:
    data = load_registry()["spokeo"].model_dump(mode="json")
    data["search"] = {"method": "manual", **search}
    return Broker.model_validate(data)


@pytest.fixture
def store(tmp_path):
    with Store.open(tmp_path / "s.db", StaticKeyProvider(), create=True) as s:
        yield s


def test_plan_fans_out_brokers_by_variants_and_skips_answered():
    brokers = [_broker()]
    items = scan.plan(brokers, PROFILE)
    assert [i.variant for i in items] == ["Jane Public, WA", "Jane Q Public, WA"]
    done = {("spokeo", "Jane Public, WA")}
    assert [i.variant for i in scan.plan(brokers, PROFILE, done)] == ["Jane Q Public, WA"]


def test_plan_needs_a_name_and_a_state():
    with pytest.raises(MRcleanError):
        scan.plan([_broker()], Profile())


def test_prefilled_url_is_quoted_and_identical_searches_are_asked_once():
    b = _broker(
        method="browser",
        url_template="https://x.spokeo.com/{first}-{last}/{state}",
        inputs=["first", "last", "state"],
    )
    items = scan.plan(
        [b], PROFILE.model_copy(update={"names": [Name(first="Jo Ann", last="Public", middle="Q")]})
    )
    # the middle-initial variant yields the same URL, so it is not asked twice
    assert len(items) == 1
    assert items[0].open_url() == "https://x.spokeo.com/Jo%20Ann-Public/WA"


def test_unprefilled_opens_search_page_or_site():
    item = scan.CheckItem(_broker(), PROFILE.search_variants()[0])
    assert not item.prefilled
    assert item.open_url().startswith("https://www.spokeo.com")


@pytest.mark.parametrize(
    "url",
    [
        "http://www.spokeo.com/Jane-Public",  # not https
        "https://spokeo.com.evil.example/x",  # look-alike host
        "https://www.whitepages.com/name/x",  # another broker
    ],
)
def test_listing_url_must_be_https_on_the_brokers_domain(url):
    with pytest.raises(ValueError, match=r"spokeo\.com"):
        scan.validate_listing_url(_broker(), url)


def test_listing_url_accepts_broker_domains():
    assert scan.validate_listing_url(_broker(), " https://www.spokeo.com/Jane-Public/p1 ")


def test_record_is_idempotent_and_tracks_listings(store):
    scan_id, done = scan.open_scan(store)
    assert done == set()
    item = scan.plan([_broker()], PROFILE)[0]
    url = "https://www.spokeo.com/Jane-Public/p1"
    scan.record(store, scan_id, item, scan.Outcome.FOUND, [url])
    scan.record(store, scan_id, item, scan.Outcome.FOUND, [url])  # re-answer: no duplicates
    assert store.conn.execute("SELECT count(*) FROM listing").fetchone() == (1,)
    assert store.conn.execute("SELECT count(*) FROM listing_event").fetchone() == (1,)
    with pytest.raises(MRcleanError):
        scan.record(store, scan_id, item, scan.Outcome.FOUND, [])

    # resume returns the same scan with the answer; finishing starts a new one next time
    assert scan.open_scan(store) == (scan_id, {("spokeo", item.variant)})
    scan.finish_scan(store, scan_id)
    new_id, new_done = scan.open_scan(store)
    assert new_id != scan_id and new_done == set()
    # all-time listings persist across scans
    [row] = scan.status(store, [_broker()], scan_id)
    assert (row.checked, row.found, row.listings) == (1, 1, 1)


def test_answers_survive_reopening_the_encrypted_store(tmp_path):
    keys = StaticKeyProvider()
    path = tmp_path / "s.db"
    with Store.open(path, keys, create=True) as s:
        scan_id, _ = scan.open_scan(s)
        scan.record(s, scan_id, scan.plan([_broker()], PROFILE)[0], scan.Outcome.NOT_FOUND)
    with Store.open(path, keys) as s:
        assert scan.open_scan(s)[1] == {("spokeo", "Jane Public, WA")}
    assert b"Jane" not in path.read_bytes()


# --- CLI ---------------------------------------------------------------------------


def _cli_setup(monkeypatch):
    assert cli.main(["init"]) == 0
    with Store.open() as s:
        save_profile(s, PROFILE)
    opened: list[str] = []
    monkeypatch.setattr("webbrowser.open", opened.append)
    return opened


def _answers(monkeypatch, *values):
    it = iter(values)
    monkeypatch.setattr(builtins, "input", lambda _prompt="": next(it))


def test_cli_scan_stops_and_resumes(data_dir, fake_keyring, monkeypatch, capsys):
    opened = _cli_setup(monkeypatch)
    searchable = cli._searchable_brokers()
    assert "acxiom" not in {b.id for b in searchable}  # upstream: nothing to search
    total = 2 * len(searchable)

    # first item: match with one bad paste then one good URL; second: stop
    first = searchable[0]
    good = f"https://{first.url.host}/Jane-Public/p1"
    _answers(monkeypatch, "m", "https://elsewhere.example/x", good, "", "q")
    assert cli.main(["scan"]) == 0
    out = capsys.readouterr().out
    assert f"{total} check(s)" in out and "Not saved" in out and "Stopped" in out
    assert len(opened) == 2

    # resume: one answer saved; answer the rest "not listed"
    _answers(monkeypatch, *["n"] * (total - 1))
    assert cli.main(["scan"]) == 0
    out = capsys.readouterr().out
    assert "1 answer(s) already saved" in out and "complete" in out

    assert cli.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "finished" in out
    line = next(ln for ln in out.splitlines() if ln.startswith(first.id + " "))
    assert line.split()[1:] == ["2", "1", "0", "0", "1"]

    # nothing personal reached the log
    log_text = "".join(p.read_text() for p in (data_dir / "logs").glob("*.log*"))
    assert "Jane" not in log_text


def test_cli_match_without_url_asks_again(data_dir, fake_keyring, monkeypatch, capsys):
    _cli_setup(monkeypatch)
    _answers(monkeypatch, "m", "", "x", "g", "q")
    assert cli.main(["scan", "--no-open"]) == 0
    out = capsys.readouterr().out
    assert "needs at least one listing URL" in out and "Please answer" in out
    assert "Open: https://" in out and "Never give a site an email" in out
    with Store.open() as s:
        assert s.conn.execute("SELECT outcome FROM check_result").fetchall() == [("gated",)]


def test_cli_status_before_any_scan(data_dir, fake_keyring, capsys):
    cli.main(["init"])
    capsys.readouterr()
    assert cli.main(["status"]) == 0
    assert "No scans yet" in capsys.readouterr().out
