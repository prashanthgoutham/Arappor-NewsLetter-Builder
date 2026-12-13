# Your Arappor – Last Month: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a reusable Claude skill plus a Python CLI that collects Arappor's posts and Tamil Nadu news on a schedule, stores them in SQLite, and produces the monthly English and Tamil newsletter (email HTML, preview, PDF, DOCX, EML, sources CSV, research notes, bundle), ending in a real November 2026 issue.

**Architecture:**
- **Scripts** do the deterministic work: connectors, storage, deduplication, the count queries, rendering and scheduling.
- **Claude**, driven by the skill, does the editorial work. It writes JSON files (`stories.json`, `selection.json`, `issue.<lang>.json`). The CLI validates them against the database, so every link resolves to a stored record, then renders them.
- Collection runs from Windows Task Scheduler with no AI involved.

**Tech Stack:**
- Python 3.12 (managed with uv): httpx, feedparser, PyYAML, Jinja2, Pillow, python-docx, python-dateutil, tzdata, googlenewsdecoder; pytest for tests.
- SQLite (standard library).
- Microsoft Edge in headless mode for PDF (`C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`).
- `schtasks` for scheduling.

**Spec:** `docs/design.md`

## Global Constraints

- Newsletter name: **Your Arappor – Last Month** / **உங்கள் அறப்போர் – கடந்த மாதம்**. The logo sits top-left in every issue, in both editions.
- **Logo:** `assets/arappor-logo.webp`. Convert it to PNG for email.
- **Donation panel:**
  - Placement: mid-issue.
  - Link: `https://donate.arappor.org`.
  - Message: an office, staff and legal cases cost money. Arappor accepts donations only from ordinary people, never from corporates or political parties. "Takes two minutes, pay with GPay."
- Timezone `Asia/Kolkata`. Every timestamp is stored as ISO-8601 with an offset.
- Default scan days: `[1, 5, 10, 15, 20, 25, "last"]`. The newsletter mode is always `manual`.
- Never send email. Never mark a source as scanned when it failed or lacks credentials; report `unavailable: <reason>` instead.
- No claim labels or badges. Arappor's posts are the core of each issue, written up in detail in Arappor's voice. Press items are summarised faithfully, with attribution.
- Quotes are copied exactly from text that was retrieved. A translation follows in brackets, marked *(translated)*.
- Never download or display publisher photographs unless they are marked permitted in the `images` table.
- **The News Minute:** collected only through Google News. Its pages are never fetched (its robots.txt blocks the "Claude" user agent).
- **Rate limits:**
  - GDELT: at most 1 request per 5 s.
  - Google News: at most 1 request per 2 s.
  - Any one host: at most 1 request per 1 s.
  - User agent: `ArapporNewsletter/1.0 (+https://arappor.org)`.
- Secrets live only in `.env` (gitignored) and are redacted from logs and the database.
- **Email HTML:**
  - table layout, inline CSS, 600 px wide;
  - no JavaScript, no external CSS;
  - absolute HTTPS image URLs in final renders;
  - every image has alt text;
  - size warning above 100 KB, with a compact variant produced.
- Gmail/Outlook footer: "reply 'unsubscribe' to stop receiving", plus the contact address from `newsletter.yaml`.
- A final render needs `image_base_url` to be set and copy approval for that language.

## Review Focus

1. **Google News URLs that won't decode.** The item is kept, linked through its Google URL, and recorded as `canonical_status="unresolved"`. It is never dropped. *Test in Task 3.*
2. **A source that times out, returns 429 or fails mid-scan.** Other sources still finish. The failing source's `last_success_at` stays unchanged, so the next scan covers the gap. *Test in Task 6.*
3. **Tamil text.** Keyword matching must not use `\b` for Tamil script. Fingerprints must normalise Unicode (NFC) so the same Tamil headline deduplicates. *Test in Task 2.*
4. **Month boundaries in IST.** An item at `2026-11-30T23:30+05:30` belongs to November. One at `2026-12-01T00:10+05:30` does not. Feed dates given in GMT or without a timezone are converted correctly. *Test in Task 7.*
5. **Claude's JSON referencing a source that doesn't exist, or a section left empty.** Validation rejects the unknown reference and names it. Empty sections are left out, and the donation panel still sits mid-issue. *Tests in Tasks 8 and 9.*

---

## File Structure

```
pyproject.toml  .gitignore  .env.example  README.md
config/sources.yaml keywords.yaml schedule.yaml newsletter.yaml
notes/                         manual monthly activity files (YYYY-MM.md)
src/arappor/
  cli.py                       argparse entry point `arappor`
  config.py                    YAML + .env loading, SourceConfig
  db.py                        schema, connect(), upserts, refs ("a12"/"s5")
  models.py                    Item, FetchResult
  http.py                      PoliteClient: UA, retries, per-host rate limit, robots
  normalize.py                 canonical_url, simhash, keyword/location match, parse_date
  connectors/__init__.py       REGISTRY by mechanism
  connectors/rss.py gnews.py gdelt.py youtube.py meta.py notes.py last30days.py
  scan.py                      run_scan, backfill, health, verify_feeds, enrich
  cluster.py                   build_events (union-find)
  period.py                    period_bounds, export_period, import_stories, month_numbers
  issue.py                     validate_selection/issue, approval state machine
  render/images.py email.py emailsafe.py docs.py eml.py bundle.py
  scheduler.py                 is_scan_day, install/remove/show via schtasks
templates/email.html.j2  preview.html.j2  partials/*.j2
skill/SKILL.md  skill/references/schemas.md  skill/references/editorial.md
tests/  tests/fixtures/
data/arappor.db  issues/YYYY-MM/   (gitignored)
```

---

### Task 1: Project scaffold, config and database

**Files:**
- Create: `pyproject.toml`, `.gitignore` (`.env`, `data/`, `issues/`, `.venv/`), `.env.example`
- Create: the four `config/*.yaml` files, `src/arappor/{__init__,config,db,models}.py`
- Test: `tests/test_config.py`, `tests/test_db.py`

**Interfaces:**
- Produces:
  - `load_config(root: Path) -> Config`, where `Config` has `.sources: list[SourceConfig]`, `.keywords: Keywords`, `.schedule: Schedule`, `.newsletter: dict`, `.root: Path`.
  - `SourceConfig(id, name, kind: "news"|"social"|"arappor", mechanism, url="", publication="", platform="", account="", filter: "keywords"|"none"="keywords", fetch_pages=True, enabled=True, params: dict)`.
  - `Keywords(topics: dict[str, list[str]], locations: list[str], arappor_names: list[str])`.
  - `secret(name) -> str | None` reads environment variables, loading `.env` first.
  - `db.connect(path) -> sqlite3.Connection` creates the schema idempotently.
  - `Item` and `FetchResult` dataclasses with the fields listed under *Data types* below.

**Data types (models.py):**
- `Item(kind: "article"|"social", source_id, url, title, published_at: datetime|None, description="", author="", publication="", platform="", account="", image_url="", linked_urls: list[str], engagement: dict, language="en", via="", raw: dict)`
- `FetchResult(source_id, status: "ok"|"partial"|"failed"|"unavailable", items: list[Item], message="")`

**Schema (db.py)** follows spec §7:
- `sources(id PK, kind, mechanism, name, status, last_success_at, last_error, last_checked_at)`
- `scan_runs(id, source_id, started_at, finished_at, status, found, new, message)`
- `articles(id, source_id, url, canonical_url UNIQUE, canonical_status, title, publication, author, published_at, description, image_url, section, language, locations, matched_keywords, topics, mentions_arappor, relevant, fingerprint, via, retrieved_at)`
- `social_posts(id, source_id, platform, account, post_url UNIQUE, published_at, text, media_urls, linked_urls, engagement, via, retrieved_at)`
- `events(id, month)`, `event_items(event_id, ref)`
- `stories(id, month, title, status, summary)`, `story_events(story_id, event_id)`, `timeline(id, story_id, date, stage, text, ref)`
- `images(id, url UNIQUE, local_file, source, permitted, basis, attribution, alt, caption)`
- `issues(month, language, status, selection_approved_at, copy_approved_at, approved_by, json, PRIMARY KEY(month, language))`
- `selections(month, section, position, story_id)`, `citations(month, language, section, ref)`
- The ref helpers `ref_for(kind, id) -> "a12"|"s5"` and `resolve_ref(conn, ref) -> dict|None` live in db.py.

**Config contents:**
- **sources.yaml**
  - Every verified feed from spec §5:
    - `hindu-chennai`, `hindu-tn`, `toi-chennai`, `tnie-chennai`, `dtnext`, `ie-chennai`, `federal`, plus `arappor-site` (`https://arappor.org/feed`, kind arappor, filter none).
  - One `gnews` source per domain, each with `params.domains` and `params.lang`:
    - English: the publishers above plus thenewsminute.com, thesouthfirst.com, livelaw.in, barandbench.com;
    - Tamil (`lang: ta`): hindutamil.in, dinamani.com, dinamalar.com, dailythanthi.com, vikatan.com, puthiyathalaimurai.com.
  - `gdelt-in`.
  - YouTube: `youtube-arappor`, channel id `UCBVOSJuMLdu9OlCBBJJruGw` (verify it matches youtube.com/c/Arappor and note the result in the YAML).
  - `last30days-x`: handle `Arappor`.
  - `meta-facebook`: page `Arappor`.
  - `meta-instagram`: user `arapporiyakkam`.
  - `notes`.
- **keywords.yaml:** the topic groups from spec §7, English and Tamil terms, locations (Chennai, Tambaram, Avadi, Tiruvottiyur, Pallavaram and Tamil Nadu districts), and `arappor_names: [Arappor, "Arappor Iyakkam", அறப்போர், "Jayaram Venkatesan"]`.
- **schedule.yaml:** `days`, `times: ["06:30"]`, `timezone`, `sources: all`, `newsletter_mode: manual`, `period: calendar_month`.
- **newsletter.yaml:**
  - `title_en`, `title_ta`, `logo`, `image_base_url: ""`, `issue_base_url: ""`, `contact_email: ""`, `donate_url`;
  - `donation: {en: {heading, body, button, note}, ta: {...}}`, written by the implementer to the Global Constraints message, with natural (not literal) Tamil;
  - `sections` (ordered keys and titles per language), `strings` (UI labels per language).

- [ ] **Step 1:** `git init`. Write `pyproject.toml` with `requires-python = ">=3.12"` and `[project.scripts] arappor = "arappor.cli:main"`. Run `uv python pin 3.12; uv sync`. Expected: `.venv` is created.
- [ ] **Step 2: Write the failing tests.**
  - `test_load_config_reads_all_sources` asserts that `hindu-chennai` has mechanism `rss`.
  - `test_secret_reads_env_not_yaml` asserts no YAML value starts with `sk-`, and that `secret("X")` returns the environment value.
  - `test_connect_creates_tables` checks that every table above exists.
  - `test_connect_is_idempotent` connects twice without error.
  - `test_ref_roundtrip` asserts `resolve_ref(conn, "a1")["url"]`.
- [ ] **Step 3:** Run `uv run pytest tests/test_config.py tests/test_db.py -v`. Expected: FAIL (import errors).
- [ ] **Step 4:** Implement config.py, db.py and models.py, and write the config files.
- [ ] **Step 5:** Run the tests. Expected: PASS.
- [ ] **Step 6:** Commit with the message `scaffold, config, schema`.

### Task 2: HTTP client and normalisation

**Files:**
- Create: `src/arappor/http.py`, `src/arappor/normalize.py`
- Test: `tests/test_normalize.py`, `tests/test_http.py`

**Interfaces:**
- Produces:
  - `PoliteClient(min_interval: dict[str, float] = {}, default_interval=1.0, retries=3)`, with methods:
    - `.get(url, **kw) -> httpx.Response`: exponential backoff on 429/5xx/timeouts; raises `FetchError` after the retries.
    - `.allowed(url) -> bool`: robots.txt check for the user agent, cached per host.
  - `canonical_url(url) -> str`: lower-cases the host, drops `utm_*`, `fbclid`, `gclid`, `ref`, `amp` params and the fragment, and trims the trailing slash.
  - `fingerprint(title: str) -> int`: 64-bit SimHash over NFC-normalised, lower-cased, punctuation-stripped tokens.
  - `hamming(a, b) -> int`.
  - `match_keywords(text, kw: Keywords) -> (topics: list[str], terms: list[str], mentions_arappor: bool)`: case-insensitive. Latin-script terms use word boundaries. Tamil terms use NFC substring matching.
  - `match_locations(text, kw) -> list[str]`.
  - `parse_date(value) -> datetime | None`: returns an aware IST datetime and accepts RFC-822, ISO-8601 and GDELT `20261127T143000Z`. Naive values are taken as IST.

- [ ] **Step 1: Write the failing tests.**
  - `test_canonical_strips_tracking`: `https://WWW.X.com/a/?utm_source=t&id=2#c` becomes `https://www.x.com/a?id=2`.
  - `test_fingerprint_same_for_punctuation_variants`.
  - `test_fingerprint_tamil_nfc`: decomposed and composed forms of the same Tamil string give the same fingerprint.
  - `test_match_keywords_tamil_no_word_boundary`: `அறப்போர் இயக்கம்` inside a sentence sets `mentions_arappor` to True.
  - `test_match_keywords_latin_word_boundary`: "RTI" matches "RTI reply" but not "PARTIES".
  - `test_parse_date_rfc822_ist`: `Sun, 13 Dec 2026 23:17:21 +0530` becomes `2026-12-13T23:17:21+05:30`.
  - `test_parse_date_gdelt`.
  - `test_client_retries_then_raises`: uses an `httpx.MockTransport` that returns 429 three times.
  - `test_client_respects_interval`: two calls to the same host are at least the interval apart (monkeypatch the clock).
- [ ] **Step 2:** Run `uv run pytest tests/test_normalize.py tests/test_http.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement both modules.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit with the message `http client and normalisation`.

### Task 3: RSS and Google News connectors

**Files:**
- Create: `src/arappor/connectors/__init__.py`, `rss.py`, `gnews.py`
- Fixtures: copy the real feeds captured on 2026-12-13 from `%TEMP%\feedtest_hindu_chennai.txt`, `feedtest_gnews_all.txt`, `feedtest_dtnext.txt` and `feedtest_federal.txt` into `tests/fixtures/`. Re-download them if they are missing.
- Test: `tests/test_connectors_feeds.py`

**Interfaces:**
- Consumes: `PoliteClient`, `parse_date`, `SourceConfig`, `Item`, `FetchResult`.
- Produces:
  - Every connector has the signature `fetch(source: SourceConfig, since: datetime, until: datetime, ctx: Ctx) -> FetchResult`, where `Ctx(client: PoliteClient, config: Config)`.
  - `REGISTRY: dict[str, Callable]` is keyed by mechanism (`rss`, `gnews`, `gdelt`, `youtube_rss`, `meta_facebook`, `meta_instagram`, `notes`, `last30days`).
  - `gnews.build_queries(domains, kw: Keywords, since, until, lang) -> list[str]` returns `site:<domain> (<t1> OR <t2> …)` with at most 8 terms per query, plus `after:YYYY-MM-DD before:YYYY-MM-DD`.
  - `gnews.resolve(url) -> (url, status)` uses googlenewsdecoder. On failure it returns `(google_url, "unresolved")`.

- [ ] **Step 1: Write the failing tests.**
  - `test_rss_parses_hindu_fixture`: 60 items, the first has a title, an IST date and an `image_url` from `media:content`.
  - `test_rss_filters_by_window`.
  - `test_gnews_publication_from_source_tag`: "The New Indian Express".
  - `test_gnews_build_queries_chunks_terms`: 20 terms give 3 queries, each containing `site:` and `after:2026-11-01 before:2026-12-01`.
  - `test_gnews_unresolved_kept` *(Review Focus 1)*: the decoder raises, the item is still returned with its Google URL, and `raw["canonical_status"] == "unresolved"`.
  - `test_gnews_tamil_params`: a `lang: ta` source uses `hl=ta&gl=IN&ceid=IN:ta`.
- [ ] **Step 2:** Run `uv run pytest tests/test_connectors_feeds.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement rss.py (feedparser over the client's response) and gnews.py. Google News requests go to the `news.google.com` host with a 2 s interval.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit with the message `rss and google news connectors`.

### Task 4: GDELT, YouTube, Meta and notes connectors

**Files:**
- Create: `connectors/gdelt.py`, `youtube.py`, `meta.py`, `notes.py`
- Test: `tests/test_connectors_other.py`, with fixtures `gdelt_sample.json` and `youtube_sample.xml` (live captures)

**Interfaces:**
- **gdelt:**
  - Query: `(<terms OR>) sourcecountry:IN` with optional `domainis:`, `mode=artlist&format=json&maxrecords=250`, plus `startdatetime`/`enddatetime`.
  - The interval for `api.gdeltproject.org` is 5.5 s.
  - A 429 after retries gives `status="partial"` with the items gathered so far.
- **youtube_rss:** `https://www.youtube.com/feeds/videos.xml?channel_id=…` produces social Items (`platform="youtube"`, image from `media:thumbnail`).
- **meta_facebook / meta_instagram:**
  - Credentials: `META_PAGE_TOKEN` and `META_PAGE_ID`, or `META_IG_USER_ID`.
  - Missing credentials give `FetchResult(status="unavailable", message="META_PAGE_TOKEN not set — needs a Page admin token")`, with no network call.
  - Facebook: `GET https://graph.facebook.com/v21.0/{page_id}/posts?fields=message,created_time,permalink_url,full_picture&since=&until=`.
  - Instagram: `/{ig_user_id}/media?fields=caption,timestamp,permalink,media_url,thumbnail_url,media_type`.
  - Paging follows `paging.next`.
  - Tokens never appear in messages.
- **notes:**
  - Parses `notes/YYYY-MM.md`. Each list line is `- YYYY-MM-DD | title | url-or-doc-ref | optional description`.
  - Produces article Items with `via="notes"` and `publication="Arappor record"`.
  - A malformed line is reported in `message` and skipped.

- [ ] **Step 1: Write the failing tests.**
  - `test_gdelt_parses_sample`.
  - `test_gdelt_429_returns_partial`.
  - `test_youtube_parses_sample_social_items`.
  - `test_meta_unavailable_without_token` (asserts no request was made).
  - `test_meta_facebook_pages_and_redacts`: a MockTransport with two pages; the token string must not appear in the result.
  - `test_notes_parses_and_reports_bad_line`.
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement the four connectors and register them.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit with the message `gdelt, youtube, meta, notes connectors`.

### Task 5: last30days connector

**Files:**
- Create: `connectors/last30days.py`
- Fixture: copy `~/.config/last30days/last-report.json` (the real "Arappor Iyakkam" run from 2026-12-07) to `tests/fixtures/last30days_report.json`
- Test: `tests/test_last30days.py`

**Interfaces:**
- `fetch(...)` runs `<py312> ~/.claude/skills/last30days/scripts/last30days.py "<topic>" --emit=json --x-handle <handle> --plan -`, with the plan JSON on stdin from `config/last30days-plan.json`. The interpreter is the project venv's Python.
- `parse_report(data: dict) -> list[Item]` maps X, YouTube and Instagram entries to social Items with `via="last30days"`.
- Exit code 2 (missing plan) or any other failure gives `status="failed"` with stderr trimmed and redacted. Python 3.12 missing gives `unavailable`.

- [ ] **Step 1:** Read `~/.claude/skills/last30days/SKILL.md`, `references/runtime.md` and `references/agent-mode.md`, plus the fixture's `reports` structure. Record in the module docstring:
  - the plan-JSON schema;
  - the item fields used (url, author, date, text, engagement);
  - the window flag, if there is one.
- [ ] **Step 2:** Write `config/last30days-plan.json` for topic "Arappor Iyakkam" and handle `Arappor`.
- [ ] **Step 3: Write the failing tests.**
  - `test_parse_report_x_items`: the fixture gives ≥1 X item with a post URL on x.com/twitter.com and an aware date.
  - `test_failure_is_reported_not_raised`: a fake subprocess with exit code 2.
- [ ] **Step 4:** Implement the connector.
- [ ] **Step 5:** Run the tests, then a live smoke test: `uv run arappor scan --sources last30days-x`. Expected: status `ok` with items, or a clear `failed` message. Either is acceptable as long as it's truthful.
- [ ] **Step 6:** Commit with the message `last30days connector`.

### Task 6: Scan orchestrator and CLI

**Files:**
- Create: `src/arappor/scan.py`, `src/arappor/cli.py`
- Test: `tests/test_scan.py`

**Interfaces:**
- Consumes: `REGISTRY`, `db`, `normalize`.
- Produces:
  - `run_scan(cfg, conn, client, source_ids: list[str]|None=None, since: datetime|None=None, until: datetime|None=None) -> list[ScanOutcome(source_id, status, found, new, message)]`.
    - Default `since` is `last_success_at - 1 day`, or the start of the current month on the first run. Default `until` is now.
    - Each source runs in its own try block.
    - `last_success_at` is updated only when the status is `ok` or `partial`, and for `partial` it is set to the newest item time.
  - `store_items(conn, items, kw) -> int` (count of new items):
    - Upserts on `canonical_url` or `post_url`.
    - Sets `relevant` to 1 for `filter: none` sources, or when keywords or Arappor are matched.
    - Social posts whose `linked_urls` match an article keep that link (it is used in Task 7).
  - `enrich(conn, client, limit=200)`: for relevant articles with no description or author whose source has `fetch_pages: true` and where `client.allowed(url)`, fetch `og:description`, `article:published_time`, `author`, `link[rel=canonical]` and `og:image` (stored as a reference only).
  - `health(conn) -> list[dict]` and `verify_feeds(cfg, client) -> list[dict]`.
- **CLI commands:**
  - `scan [--sources a,b] [--since D] [--until D] [--scheduled]`
  - `backfill YYYY-MM` (runs gnews, gdelt, notes and youtube over the month)
  - `health`
  - `verify-feeds`
  - `items --month M [--publisher P] [--topic T] [--location L] [--q TEXT]`
- Tables print through a plain formatter.

- [ ] **Step 1: Write the failing tests.**
  - `test_rescan_does_not_duplicate`.
  - `test_failed_source_keeps_last_success_and_others_continue` *(Review Focus 2)*: one fake connector raises and one succeeds.
  - `test_unavailable_is_recorded_as_unavailable_not_ok`.
  - `test_relevance_filter_keywords_vs_none`.
  - `test_secrets_redacted_in_scan_runs`: the error contains `token=abc` and the stored value contains `token=***`.
  - `test_enrich_skips_robots_disallowed_and_no_fetch_sources`.
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement scan.py and the cli.py commands above.
- [ ] **Step 4:** Run the tests. Expected: PASS. Then run `uv run arappor verify-feeds` and `uv run arappor scan`. Expected: a table where every source shows ok, partial, failed or unavailable, and Meta shows unavailable.
- [ ] **Step 5:** Commit with the message `scan orchestrator and cli`.

### Task 7: Events, period export, stories and counts

**Files:**
- Create: `src/arappor/cluster.py`, `src/arappor/period.py`
- Test: `tests/test_period.py`

**Interfaces:**
- `period_bounds("2026-11") -> (2026-11-01T00:00+05:30, 2026-12-01T00:00+05:30)` (half-open).
- `build_events(conn, month) -> int` uses union-find over the month's relevant items. Two items join when:
  - their canonical URLs are the same; or
  - the Hamming distance between title fingerprints is ≤ 10 (keep the threshold a module constant); or
  - a social post links to the article.
- `export_period(conn, month, out: Path) -> Path` writes `issues/M/work/period.json`:
  - `{month, items: [{ref, kind, title, publication|platform, url, published_at, description, topics, locations, mentions_arappor, via}], events: [{event_id, refs}]}`;
  - Arappor's own items come first.
- `import_stories(conn, month, path) -> int` reads `stories.json`:
  - format: `[{title, status: pending|concluded|under_investigation|unresolved, summary, event_ids, timeline: [{date, stage: investigation|coverage|govt_response|court|development|status, text, ref}]}]`;
  - an unknown ref or event_id raises `ValueError` naming it;
  - re-importing replaces that month's stories.
- `month_numbers(conn, month) -> {social_posts, articles, stories, govt_responses, court_developments, ongoing}`, all computed by SQL:
  - `stories` counts the stories selected for the issue;
  - the next two count timeline stages among selected stories;
  - `ongoing` counts selected stories with status pending, under_investigation or unresolved.
- CLI: `period M`, `stories import M`.

- [ ] **Step 1: Write the failing tests.**
  - `test_period_bounds_ist_edges` *(Review Focus 4)*: 23:30 IST on 30 Nov is inside the period, 00:10 IST on 1 Dec is not, and a GMT feed date of `Sun, 30 Nov 2026 19:00:00 GMT` (01 Dec 00:30 IST) is outside.
  - `test_events_join_syndicated_titles`.
  - `test_events_join_social_link`.
  - `test_events_do_not_join_unrelated`.
  - `test_import_stories_rejects_unknown_ref`.
  - `test_month_numbers_from_records` (seeded database, exact counts).
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement cluster.py and period.py.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit with the message `events, period export, stories, counts`.

### Task 8: Selection, issue validation and approvals

**Files:**
- Create: `src/arappor/issue.py`, `skill/references/schemas.md` (the JSON schemas below, for Claude)
- Test: `tests/test_issue.py`

**Interfaces:**
- **`selection.json`:** `{month, cover_story_id, sections: {major|investigations|civic|government|courts|watch: [story_id…]}, social_refs: [ref…]}`.
- **`issue.<lang>.json`:**
  - top level: `{month, language: en|ta, cover: {story_id, headline, dek, intro, image_ref|null}, sections: [{key, stories: […]}], social: [{ref, context}], editor_note}`;
  - each story: `{story_id, kicker, headline, summary, body: [para], arappor_highlighted, media_reported, latest, timeline: [{date, text, refs}], image_ref|null, refs}`.
- `validate_selection(conn, sel) -> list[str]` and `validate_issue(conn, issue) -> list[str]` return error strings. They check that every `story_id`, `ref` and `image_ref` exists, that `language` is valid, that the month matches, and that every story has ≥1 ref.
- **State machine** in `issues.status`: `draft → selection_approved → copy_approved → rendered`.
  - `approve(conn, month, stage: "selection"|"copy", lang: str|None, by: str)`.
  - Copy approval is per language and requires selection approval first.
  - Saving a new `issue.<lang>.json` after copy approval resets that language to `selection_approved`.
- CLI: `select save M path`, `issue save M lang path`, `approve M --stage selection|copy [--lang en|ta] --by NAME`, `status M`.

- [ ] **Step 1: Write the failing tests.**
  - `test_validate_issue_unknown_ref_named` *(Review Focus 5)*: the error text contains `a999`.
  - `test_validate_story_without_refs_rejected`.
  - `test_copy_approval_requires_selection`.
  - `test_resave_resets_copy_approval`.
  - `test_approval_per_language`.
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement issue.py and write schemas.md.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit with the message `issue validation and approvals`.

### Task 9: Email renderer, design and preview

**Files:**
- Create: `src/arappor/render/images.py`, `email.py`, `emailsafe.py`; `templates/email.html.j2`, `templates/preview.html.j2`, `templates/partials/{masthead,cover,numbers,story,donation,social,watch,directory,footer}.j2`
- Test: `tests/test_render_email.py`, `tests/test_emailsafe.py`

**Interfaces:**
- `prepare_images(conn, cfg, issue, outdir) -> dict[image_ref, ImageInfo(file, url, alt, caption, attribution, link)]`:
  - makes the logo PNGs (`logo.png` at 240 px and `logo@2x.png` at 480 px, from the webp, with Pillow);
  - downloads only Arappor-owned media (Arappor social posts, YouTube thumbnails) or images marked `permitted=1`;
  - writes `newsletter-images/attribution.json`;
  - `url` is `image_base_url + file` when final, or the relative `newsletter-images/<file>` when draft.
- `render_email(conn, cfg, month, lang, final: bool) -> RenderResult(html: str, size_bytes: int, compact_html: str|None, warnings: list[str])`:
  - **Inputs:** `month_numbers`, the config donation copy, and the directory (relevant period items not cited, grouped by section topic).
  - **Masthead:** the logo top-left. Beside it, `title_en` above `title_ta` (the order is reversed for `ta`), with the month and year below.
  - **Section order:** taken from `newsletter.yaml`. Empty sections are left out. The donation partial goes after the content section at index `ceil(n/2)-1` of the n rendered content sections.
  - **Design:** palette `#A50A05` / `#5C0603` / `#FAF7F2` / `#1A1A1A`; Georgia-stack headings; Tamil stack `'Noto Sans Tamil','Nirmala UI','Latha',sans-serif`; 600 px tables; bulletproof buttons.
  - **Footer:** the unsubscribe line and contact address.
  - **Size:** if over 100 KB, also produce `compact_html` (story body replaced by summary plus a "Read the full story" link to `issue_base_url#story-<id>`).
  - **Final mode:** raise `RenderError` when `image_base_url` is empty or copy approval is missing.
- `check_email_html(html, final: bool) -> list[str]` reports:
  - `<script>`, `<link rel=stylesheet>`;
  - inline `display:flex|grid` or `position:`;
  - an `<img>` without alt, or (when final) without an absolute HTTPS src;
  - a non-absolute `href` other than `mailto:`/`#`;
  - any table wider than 600.
- `render_preview(result, month, lang) -> str`:
  - a toolbar with "Copy newsletter" (Clipboard API `ClipboardItem` holding a `text/html` blob of the email), "Copy HTML source", and links to the PDF, DOCX and bundle;
  - the email in an iframe via `srcdoc`.
- CLI: `image permit URL --basis TEXT --attribution TEXT` sets `permitted=1` with the stated basis.
- CLI: `render M [--lang en|ta|all] [--final]` writes `issues/M/<lang>/newsletter.html`, `newsletter-preview.html` and, if produced, `newsletter-email-compact.html`, then prints the size and warnings.

- [ ] **Step 1: Write the failing tests**, using a seeded database plus a fixture issue JSON.
  - `test_masthead_logo_and_both_titles_top`: the logo `<img>` comes before the first story, and both title strings appear before the cover.
  - `test_tamil_edition_title_order_and_lang_attr`.
  - `test_donation_in_middle_with_link` *(Review Focus 5)*: with 5 sections it follows the 3rd; with 2 sections (others empty) it follows the 1st; `https://donate.arappor.org` is present.
  - `test_all_story_links_resolve_to_db_urls`.
  - `test_numbers_match_month_numbers`.
  - `test_final_requires_image_base_url`.
  - `test_compact_produced_over_100kb`.
  - `test_emailsafe_flags_script_flex_relative_img`.
  - `test_rendered_email_passes_emailsafe`.
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement images.py, emailsafe.py, the templates, email.py and the preview, following the visual system in spec §9.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Render the fixture issue and open `newsletter-preview.html` in the built-in browser at 1280 px and 375 px. Look at the screenshots: the masthead reads well, Tamil renders, and the donation panel stands out. Fix any visual problems.
- [ ] **Step 6:** Commit with the message `email renderer, design, preview`.

### Task 10: PDF, DOCX, EML, sources CSV, research notes and bundle

**Files:**
- Create: `src/arappor/render/docs.py`, `eml.py`, `bundle.py`
- Test: `tests/test_outputs.py`

**Interfaces:**
- `render_pdf(html_path, pdf_path)`: `msedge --headless=new --disable-gpu --no-pdf-header-footer --print-to-pdf=<pdf> file:///<html>`. If Edge is missing, raise a clear `RenderError`.
- `render_docx(conn, cfg, issue, images, path)`: built with python-docx from the issue JSON (not from the HTML). Includes the logo, both titles, the sections, a donation box and hyperlinked sources. The Tamil run font is `Nirmala UI`.
- `render_eml(html, images, path, subject)`: `multipart/related`; image `src` values are rewritten to `cid:<file>`; the headers carry no From/To, and the subject comes from the month/language strings.
- `write_sources_csv(conn, month, path)`: columns `ref,kind,title,publication_or_platform,url,published_at,retrieved_at,via,cited_in`.
- `write_research_md(conn, month, path)`:
  - per-source scan status for the month, including unavailable sources and why;
  - coverage gaps;
  - stories with their timelines and refs;
  - Claude's editorial notes from `issues/M/work/notes.md`, if present.
- `make_bundle(month) -> Path`: `issues/M/bundle.zip` containing both language folders, `newsletter-images/`, the CSV and the research notes.
- CLI: `render` also produces the PDF, DOCX and EML. `bundle M`.

- [ ] **Step 1: Write the failing tests.**
  - `test_eml_has_cid_images_and_no_external_srcs`.
  - `test_docx_contains_titles_and_donate_link`.
  - `test_sources_csv_has_every_cited_ref`.
  - `test_research_md_lists_unavailable_sources`.
  - `test_bundle_contains_expected_files`.
  - `test_pdf_created` (skip if Edge is absent).
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement the three modules.
- [ ] **Step 4:** Run the tests. Expected: PASS. Open the PDF and check that the Tamil glyphs render (not boxes).
- [ ] **Step 5:** Commit with the message `pdf, docx, eml, csv, research, bundle`.

### Task 11: Scheduler

**Files:**
- Create: `src/arappor/scheduler.py`
- Test: `tests/test_scheduler.py`

**Interfaces:**
- `is_scan_day(d: date, days: list[int|"last"]) -> bool`. "last" means the last day of that month, and a day past the month's end (such as 31) maps to the last day.
- `install(cfg) -> list[str]` creates one daily `schtasks` task per configured time, named `ArapporNewsletter-Scan-HHMM`. Each runs `<venv>\Scripts\arappor.exe scan --scheduled` with the project root as the working directory and a log under `data/logs/`.
- `remove()` and `show()` are the matching operations.
- `scan --scheduled` exits 0 without scanning when `is_scan_day(today_IST)` is false. On the last day of the month, its log says "November issue is due — run /arappor-newsletter".
- CLI: `schedule install|remove|show`.

- [ ] **Step 1: Write the failing tests.**
  - `test_last_day_feb_and_dec`.
  - `test_day_31_in_30_day_month`.
  - `test_install_builds_expected_schtasks_args` (monkeypatch subprocess and assert the argument list).
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement the scheduler.
- [ ] **Step 4:** Run the tests. Expected: PASS. Then run `uv run arappor schedule install` and `schedule show`. Expected: the task is listed.
- [ ] **Step 5:** Commit with the message `scheduler`.

### Task 12: The Claude skill

**Files:**
- Create: `skill/SKILL.md`, `skill/references/editorial.md` (plus `schemas.md` from Task 8)
- Modify: `src/arappor/cli.py` (add `skill install`, which copies `skill/` to `~/.claude/skills/arappor-newsletter/`)
- Modify: `README.md`, which covers setup, `.env` keys (META_*, SCRAPECREATORS_API_KEY, optional search keys) and the monthly routine.

**SKILL.md contents:**
- **Frontmatter:** `name: arappor-newsletter`. The description triggers on "build last month's issue", "Arappor newsletter", "scan sources", and "add a publication/keyword/schedule".
- **Monthly workflow** (spec §6), with exact commands:
  1. `scan` / `backfill`, then `health`.
  2. `period M`.
  3. Read `period.json`. Open key articles with WebFetch (never thenewsminute.com pages) to understand them.
  4. Write `stories.json`, then run `stories import`.
  5. Write `selection.json`, then run `select save`.
  6. **Gate 1:** show the user the selection table and wait for approval, then run `approve --stage selection`.
  7. Write `issue.en.json`, then `issue.ta.json` (natural Tamil), then run `issue save` and `render M` (draft) and show both previews.
  8. **Gate 2:** the user approves each language, then run `approve --stage copy`.
  9. `render M --final` (if `image_base_url` is empty, ask the user for the arappor.org link and set it), then `bundle M`, then report the paths and sizes.
- **Editorial rules** (from `editorial.md`):
  - Arappor's posts are told in detail, in Arappor's voice, with no claim labels.
  - Press is summarised faithfully, with attribution.
  - Never invent facts, figures, quotes or links. Every story uses refs from `period.json`.
  - Quotes are exact, and translations are marked *(translated)*.
  - Don't link stories on keyword overlap alone; state the reason for each link in `notes.md`.
  - Rank by public importance, with Arappor's work first, never by engagement.
- **Recipes** for editing `sources.yaml`, `keywords.yaml` and `schedule.yaml` (with `schedule install` afterwards), running `verify-feeds`, regenerating one section (edit only that section in `issue.<lang>.json`, then `issue save` and `render`), and marking an image as permitted.

- [ ] **Step 1:** Write `SKILL.md` and `editorial.md`, and add `skill install`.
- [ ] **Step 2:** Run `uv run arappor skill install`. Expected: `~/.claude/skills/arappor-newsletter/SKILL.md` exists.
- [ ] **Step 3:** Commit with the message `claude skill`.

### Task 13: The real November 2026 issue, end to end

- [ ] **Step 1:** Run `uv run arappor backfill 2026-11`, then `uv run arappor scan --sources last30days-x,youtube-arappor,arappor-site`, then `uv run arappor health`. Record which sources returned items and which were unavailable.
- [ ] **Step 2:** Follow `skill/SKILL.md` steps 2–5 on real data: `period`, read the items, write `stories.json` and `selection.json`.
- [ ] **Step 3:** **Gate 1.** Present the selection to the user and stop for approval.
- [ ] **Step 4:** After approval, write both editions and render the drafts. Run `check_email_html` (no errors). Take screenshots at desktop and mobile widths for both languages. Open the PDF and DOCX.
- [ ] **Step 5:** **Gate 2.** Present the previews and the research notes, and stop for approval of each language. A final render waits for the user's arappor.org image link. Until then, the `.eml` with embedded images is the deliverable that works.
- [ ] **Step 6:** Run the full test suite: `uv run pytest -q`. Expected: everything passes. Commit with the message `november 2026 issue run`.
