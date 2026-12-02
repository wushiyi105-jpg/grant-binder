# Grant Binder

**A local submission binder for grant applications.** It turns a funding call into versioned requirements, owners, attachments, deadlines, and a real submission folder.

## What it solves

A deadline is not a single number. A call can be revised, an old confirmation can become stale, an attachment can expire before the planned submission date, and a conditional requirement can disappear when the applicant type changes. Grant Binder keeps those facts together:

- two call versions (`CALL-MICRO-2027-V1`, `CALL-MICRO-2027-V2`) with superseded/active state;
- four applicability types: all, first-time, renewal, has-partner;
- five working states: ready, missing, review, optional-open, not-applicable;
- owner, source quote, source location, per-requirement due date, and attachment expiry;
- one application revision and a 409 guard against stale edits;
- a frozen check snapshot and a deterministic ZIP submission packet.

The bundled sample produces:

> **7 required: 3 ready, 2 missing, 2 need review; 1 optional not supplied.**

## Run

```powershell
uv sync --locked
uv run python -m grant_binder seed
uv run python -m grant_binder web --port 8000
```

Open `http://127.0.0.1:8000`.

```powershell
uv run python -m grant_binder demo
uv run python -m grant_binder demo --json
uv run python -m grant_binder export --out-dir examples
uv run python -m grant_binder doctor
```

## Main workflow

1. Read the active call version and compare it with the previous one.
2. Review every requirement's applicability, owner, due date, source quote, and attachments.
3. Upload original files; each gets a SHA-256, verification state, and optional expiry.
4. Confirm requirements; a confirmation creates a new application revision.
5. Run a frozen check; stale revisions, expired attachments, missing owners, and early due dates are surfaced.
6. Download the manifest CSV, checklist Markdown, and the actual ZIP directory.

## Real artifacts

`examples/` is exported from the current SQLite check `CHK-MICRO-2027-R2`:

- `submission-manifest.csv`
- `submission-checklist.md`
- `grant-binder-CHK-MICRO-2027-R2.zip`
- `check.json`
- `SHA256SUMS.txt`

The ZIP contains numbered section folders, uploaded files, missing/ review notes, `manifest.json`, and the two exports. The same snapshot is used by the page, CSV, Markdown, and ZIP.

## AI boundary

The assistant does two read-only jobs.

**Read a call**: it proposes `title / funder / version_label / deadline_* / requirements_text` from pasted call text. Every proposal is marked "needs confirmation"; nothing is written to the formal application without the user's form submission.

**Review the application**: v0.1.5 adds a review judgment, explanation, four-section review memo, and a read-only tool plan. Only the application, call metadata, deadline, counts, requirement status/owner/attachment counts and expiry dates, and the latest check revision are sent. Call body text, `source_quote`, attachment filenames/content, notes, contacts, API keys, base URLs, and local paths are not sent. The model can only use `application_context / blocking_items / item_context / submission_basis / finish`, at most five steps. The domain layer computes a risk floor first, so the model cannot downgrade it; unsafe phrases such as "can submit directly" are blocked. A consent page is required, and memo conflict returns 409 instead of overwriting.

If no model is configured, or the request fails, the original text or consent page is kept and manual entry still works. API keys are stored locally with Fernet encryption and masked in the UI.

A real model call with a real user key has **not** been verified in this repository. CI never calls a third-party model. UI evidence uses a local OpenAI-compatible stub, not a real model quality result.

## Stack

FastAPI, Jinja2, SQLite, SQLAlchemy 2.0, Alembic, Pydantic, Typer, Python ≥3.10.

## Known limits

- Local single-user app; no login, roles, or multi-tenant isolation.
- It checks only recorded requirements and uploaded files; it is not legal advice and does not replace the funder's final portal validation.
- Real user trials, weak-network behavior, and mobile keyboard behavior are not verified.
- AI extraction quality depends on the model and source text.

## License

MIT.

## Author

shiyi · GitHub [@wushiyi105-jpg](https://github.com/wushiyi105-jpg) · 18384198104
