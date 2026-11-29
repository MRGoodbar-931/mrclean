# MRclean

A re-runnable tool that finds your personal information on data brokers and
people-search sites, and drives its removal through each broker's opt-out
process. It tracks what it found and what it requested, so later runs catch
relistings and newly added brokers.

> **Status: pre-alpha (milestone 1).** The safety layer, the encrypted store,
> the identity profile and a 10-broker registry exist. Scanning and removal come
> in milestones 2 and 3 (see [BACKLOG.md](BACKLOG.md)).

## Why another one?

Commercial services such as Optery, DeleteMe and Incogni do this for a
subscription fee, with your data on their servers. Open-source projects either
cover OSINT discovery (Sherlock, Maigret, holehe) or publish opt-out
instructions (the Big Ass Data Broker Opt-Out List, the state broker
registries), but nothing standardises the loop: **scan → request removal →
verify → re-scan on a schedule**, with your data never leaving your machine.

## Safety model

MRclean handles exactly the data it exists to remove, so leaking that data is
the worst failure it can have. Defense in depth:

| Layer | What it does |
| --- | --- |
| Data dir outside the repo | Data lives in `%USERPROFILE%\.mrclean` / `~/Library/Application Support/mrclean` / `~/.local/share/mrclean`. The tool **refuses to run** if the data dir is inside any git work tree or a cloud-sync folder. |
| Deny-by-default `.gitignore` | Everything is ignored unless explicitly allow-listed. Data-shaped files (`*.db`, `*.csv`, `*.eml`, screenshots, etc.) stay ignored even inside allowed dirs. |
| PII pre-commit guard | Checks staged files against salted HMAC digests of **your** identifiers. It fails closed when unarmed and never prints the matched value. |
| gitleaks | Generic secret scanning, in pre-commit and CI. |
| Redacted logging | Emails, phone numbers and registered identity strings are scrubbed from every log record, including tracebacks. |
| Encrypted storage | The profile and all state live in a SQLite database that exists on disk only as one AES-256-GCM encrypted, tamper-evident file. Its key is held in the OS credential store (Windows Credential Manager, Keychain, Secret Service), never on disk in plaintext. |

See [SECURITY.md](SECURITY.md) for the threat model and how to report issues.

## Install

You need Python 3.11 or newer and git. Every command below runs from the **repository root**
(the folder that contains `pyproject.toml`), not from `src`.

**Windows (Command Prompt):**

```bat
git clone https://github.com/MRGoodbar-931/mrclean
cd mrclean
py -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
pre-commit install
```

In PowerShell, activate with `.venv\Scripts\Activate.ps1` instead. On macOS or Linux, use
`python3 -m venv .venv` and `. .venv/bin/activate`.

`pip install -e .` installs the `mrclean` command into the venv, so it only works while the
venv is active. Your prompt shows `(.venv)` when it is. In a new terminal, `cd` to the repo and
activate it again, or call it directly as `.venv\Scripts\mrclean`.

## First run

```bat
mrclean init          :: creates the data folder and encrypted store; the key goes to your OS credential store
mrclean key backup    :: prints the recovery key once; save it in your password manager
mrclean profile add name
mrclean doctor        :: every line should say OK
```

### Adding your profile

`mrclean profile add <kind>` takes **no value on the command line**. It asks for each field,
so your details never land in your shell history. Run it once per entry. Kinds are `name`,
`address`, `phone`, `email` and `username`.

```text
> mrclean profile add name
Kind (current/former/alias) [current]: former
First: Jane
Middle (optional): Quinn
Last: Doe
Saved. 2 new identifier(s) added to the PII commit guard.

> mrclean profile add address
Street line (optional, used only to match results locally): 1234 Elm Street Apt 5
City: Spokane
State (2 letters): WA
ZIP (optional): 99201
Current address? (y/n) [n]: y
```

(Example data is fictional.)

Address fields:

| Field | Format | Notes |
| --- | --- | --- |
| Street line | `1234 Elm Street Apt 5` | Optional. It's never sent to a broker. It's only used to recognise your listings, and it arms the commit guard. |
| City | `Spokane` | Required. Sent only if a common name forces a narrower search. |
| State | `WA` | Required, two-letter code. With your name, this is what searches send. |
| ZIP | `99201` or `99201-1234` | Optional, local matching only. |
| Current | `y` / `n` | Mark your current address. Add past addresses too, because brokers keep them for years. |

Add every name you've been listed under (maiden, former, nicknames as `alias`) and every
state you've lived in. Coverage comes from those combinations. `mrclean profile variants`
shows exactly what will be searched. Use `mrclean profile show` and
`mrclean profile remove <kind> <index>` to review or fix entries.

### Everyday commands

```bat
mrclean doctor            :: health check
mrclean registry list     :: brokers, in the order they'll be worked
mrclean profile variants  :: the exact queries a scan will send
mrclean scan              :: check each broker for you in your browser (resumable)
mrclean status            :: what the latest scan found
```

Full usage is in [docs/usage.md](docs/usage.md).

## License

MIT. See [LICENSE](LICENSE).
