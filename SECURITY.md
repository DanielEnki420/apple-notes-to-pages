# Security Policy

## Scope and threat model

`export-notes` is a local, single-user command-line tool. It reads your Apple
Notes through macOS automation, writes plain-text copies to `work/` while it
runs, and stores the finished document in iCloud Drive.

What it is designed to guarantee:

- **Read-only access to Notes.** No note is modified, moved or deleted.
- **No network access.** Nothing leaves your Mac through this tool; images are
  taken only from the note itself, never fetched.
- **No overwriting of existing files.** Results are moved with an atomic
  "fail if it exists" rename.
- **No code from note content.** Titles, folder names and note text are never
  interpolated into AppleScript/JXA source, shell commands or `python -c`
  programs; paths and options are passed as arguments and validated; XML output
  is escaped.
- **Private working files.** `work/` and `logs/` are owner-only; logs and the
  JSON report contain no titles or text.
- **No bypass of macOS protections** (TCC/Automation prompts, SIP, sandbox).
  Pages' sandbox is respected by staging inside Pages' own container.

What it does **not** protect against:

- Anyone who can already run code as your user or read your files (the
  intermediate files in `work/` are plain text until you run `--cleanup`).
- Synchronisation of `work/` if you put the project folder in a synced folder.
- Content fidelity inside Pages (Pages' import is not verifiable from outside).
- iCloud synchronisation behaviour: a same-named file that exists in iCloud but
  has not synced to this Mac yet may lead to iCloud's own "Name 2" renaming.

## Reporting a vulnerability

Please report privately through GitHub: **Security → Report a vulnerability** on
<https://github.com/DanielEnki420/apple-notes-to-pages/security/advisories/new>.
If that option is not available, open an issue asking for a private channel
**without** describing the vulnerability or including any note content.

Please do not attach real notes, logs with personal content, or credentials.
Synthetic reproductions (see `tests/`) are ideal. There is no bug bounty.

## Security-relevant checks in this repository

- `python3 tests/mutation_check.py` — shows that the tests fail when overwrite
  protection, validation, report logic or privacy rules are deliberately broken.
- `python3 tests/secret_scan.py --history` — dependency-free secret scan.
- CI (`.github/workflows/ci.yml`) runs with read-only `contents` permission, uses
  a commit-pinned `actions/checkout`, no secrets, and no `pull_request_target`.
