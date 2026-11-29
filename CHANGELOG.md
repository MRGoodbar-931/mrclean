# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added (milestone 2)
- Assisted scan (`mrclean scan`): for each people-search broker x search variant,
  MRclean opens the broker in your browser, you say whether you're listed, and the
  answer and listing URLs are saved to the encrypted store as you go. Scans resume
  after a stop. Identical pre-filled searches are asked once. Chosen over automated
  HTTP scanning after live probes on 2026-11-28 found bot walls or non-automatable
  search on all seven brokers tested.
- `mrclean status`: per-broker results of the latest scan and all-time listings.
- Scan answer `g` (gated) for sites that want an email, phone, account or payment
  before showing results, and a prompt not to hand one over. Store schema version 3
  rebuilds the check table to allow it, keeping answers already given.
- Store schema version 2 (scan, check result, listing, listing event tables).
  Existing stores upgrade in place on first open.

### Changed (milestone 2, registry checked against the live sites)
- SmartBackgroundChecks and That's Them were checked against their live opt-out forms
  (`verified_live`). SmartBackgroundChecks has a CAPTCHA, so its mode is now `manual`.
- PeopleConnect's suppression covers name searches only. Phone, email and address
  lookups still show you, and the notes now say so.
- Fixed moved opt-out URLs: BeenVerified (`/svc/optout/search/`) and Whitepages
  (`/suppression-requests`). Whitepages also has a CAPTCHA.
- Processing times recorded for Spokeo (24-48 h), SmartBackgroundChecks (3 days)
  and Acxiom (up to 2 weeks).
- BeenVerified's opt-out, MyLife and Nuwber returned bot-check pages (403) to plain HTTP
  from a home connection, and are marked as needing your own browser.

### Changed
- README: Windows-first install steps (run from the repo root, venv activation),
  a first-run walkthrough, and `profile add` usage with the address field format.
- `profile add <kind> <value>` now explains that values are prompted for (keeping them
  out of shell history) instead of failing with a bare argparse error.

### Added (milestone 1)
- Broker registry: one strict, schema-validated YAML file per broker, with
  parent/child ordering, an opt-out mode (`auto` / `assisted` / `manual`), query-hygiene
  limits on search templates, and freshness tracking (`last_verified`, `verified_live`).
- 10 seed brokers from the Big Ass Data Broker Opt-Out List: PeopleConnect (Intelius
  family), BeenVerified, Spokeo, Whitepages, MyLife, SmartBackgroundChecks, Nuwber,
  That's Them, FastPeopleSearch, Acxiom.
- Encrypted store: SQLite kept in memory and persisted as one AES-256-GCM file
  (`cryptography`), with a random key in the OS credential store. Writes are atomic,
  tampering is detected, an OS lock blocks concurrent runs, and migrations are versioned.
  SQLCipher was dropped after its bindings had no Windows wheel for Python 3.15.
- CI tests the latest stable Python (`3.x`) on Linux and Windows, and runs weekly
  so a new Python release that breaks installation is caught without a commit.
- Identity profile in the store, with name x state search fan-out.
- CLI: `key backup/restore`, `profile add/show/remove/variants`, `registry validate/list`.
  `doctor` now checks the store, the profile and the registry too.
- Adding a profile identifier also registers it with the PII commit guard, and the
  log redactor learns profile literals on every run.

### Fixed
- The registry rejected entries dated today in UTC when run in a time zone still on
  the previous day (e.g. Pacific evenings), failing `doctor`, `scan` and 13 tests.
  A `last_verified` date now counts as future only if no time zone has reached it.
- Windows: the default data dir moved from `%LOCALAPPDATA%\mrclean` to
  `%USERPROFILE%\.mrclean`. Packaged (MSIX) apps such as the Claude desktop app
  have AppData writes silently redirected into a private container, so a terminal
  and an app-launched process saw two different data dirs. Data dirs inside an
  MSIX `Packages\<app>\LocalCache` container are now refused.

### Added
- Project scaffold: packaging, CLI entry point (`mrclean init`, `doctor`, `pii`).
- Data dir guard: refuses data dirs inside a git work tree or cloud-sync folder.
- Deny-by-default `.gitignore`.
- PII pre-commit guard using salted HMAC-SHA256 digests of registered identifiers.
  It fails closed and never echoes matches.
- Logging filter that redacts emails, phone numbers and registered identity strings.
- gitleaks, ruff and pytest in pre-commit and CI.
