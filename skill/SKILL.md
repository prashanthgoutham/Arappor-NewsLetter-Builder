---
name: arappor-newsletter
description: Build and maintain "Your Arappor – Last Month", Arappor Iyakkam's monthly English and Tamil newsletter. Use when asked to build last month's issue, make the Arappor newsletter, scan or backfill news and social sources, check source health, edit the story selection or copy, render the HTML/PDF/DOCX/EML, or add a publication, keyword, social account or scan schedule.
---

# Your Arappor – Last Month

The Python CLI `arappor` (in the project folder below) collects and stores items, validates what you write, and renders
the outputs. **You do the editorial work**: reading, grouping into stories, choosing, and writing both editions. Two
human approval gates are mandatory. Nothing is ever emailed automatically.

- Project: `C:\Coding Projects\Arappor News Letter` (run every command from there, as `uv run arappor ...`).
- Read `references/editorial.md` before writing anything, and `references/schemas.md` for the JSON files.
- `M` below is the issue month, `YYYY-MM` (an issue covers one calendar month, Asia/Kolkata). On or after the
  1st, "last month's issue" means the previous month.
- Set `PYTHONIOENCODING=utf-8` if Tamil prints as errors in the terminal.

## Monthly workflow

1. **Collect.** Scheduled scans may already have run. Then:
   - `uv run arappor backfill M`: Google News, GDELT, feeds and notes for the whole month (20–40 min; run it in the
     background).
   - `uv run arappor scan --sources last30days-x,youtube-arappor`: X posts (via last30days) and YouTube.
     last30days only reaches back about 30 days. If the month is older, import a saved report with
     `uv run arappor import-last30days <report.json>`.
   - `uv run arappor rescore --resolve 200`: re-judge relevance and retry Google News links left undecoded.
   - `uv run arappor health`: note every source that is `failed`, `partial` or `unavailable`, and why. Tell the user
     plainly. Never describe an unavailable platform as scanned.
2. **Export.** `uv run arappor period M` writes `issues/M/work/period.json` (relevant items, Arappor's first, each
   with a `ref` and `event_id`).
3. **Read.** Read `period.json`. Open the key articles and posts with WebFetch to understand them. **Never fetch
   thenewsminute.com pages** (their robots.txt disallows it; use the Google News title and description only).
   Use `uv run arappor items --month M --q <word>` to search.
4. **Stories.** Write `issues/M/work/stories.json` and `issues/M/work/notes.md` (why events were linked), then
   `uv run arappor stories import M`. Fix and re-run if it reports errors.
5. **Selection.** Write `issues/M/work/selection.json`, then `uv run arappor select save M`.
6. **Gate 1: stop.** Show the user the selection table: cover, each section's stories with status, and the social
   posts, plus the sources that were unavailable. Ask for approval or changes. Only after they approve, run
   `uv run arappor approve M --stage selection --by "<their name>"`.
7. **Write.** Write `issues/M/work/issue.en.json`, then `issue.ta.json` (natural Tamil, the same stories and refs).
   The copy must match the approved selection exactly (same cover, same stories per section, same social posts);
   to change the selection, save it again and go back to gate 1.
   Run `uv run arappor issue save M en`, `uv run arappor issue save M ta`, then `uv run arappor render M` (drafts).
   Show the user both `issues/M/<lang>/newsletter-preview.html` files (and the PDFs), with any notes the render printed.
   Drafts are stamped "DRAFT" and are never bundled.
8. **Gate 2: stop.** The user approves each language separately. Make the changes they ask for (edit only the
   affected part of `issue.<lang>.json`, then `issue save` and `render` again). After a clear approval, run
   `uv run arappor approve M --stage copy --lang en --by "<name>"` (and the same for `ta`).
9. **Final.**
   - Images must be hosted on arappor.org. If `image_base_url` in `config/newsletter.yaml` is empty, ask the user to
     upload `issues/M/newsletter-images/` and give you the folder link. Set it (ending in `/`).
   - If an edition is over 100 KB (the draft render says so), the final render also needs `issue_base_url`: the
     arappor.org folder where the bundle's `en/` and `ta/` folders are uploaded. The compact email links each story to
     `<issue_base_url>/<lang>/newsletter.html`.
   - `uv run arappor render M --final`, then `uv run arappor bundle M`.
   - Report the paths and sizes. If the email is over 100 KB, a compact version is also written
     (`newsletter-email-compact.html`), and Gmail would clip the full one.
   - Tell the user how to send it: open the preview, choose **Copy newsletter** (or **Copy compact newsletter** when it is offered), and paste into a new Gmail or
     Outlook message (or open `newsletter.eml` in Outlook). The user sends it. You never do.

## Recipes

- **Add a publication.** Add an entry to `config/sources.yaml` under the gnews sources (copy the `gnews-dtnext` line;
  set `id`, `name`, `params.domains`, and `params.lang`: `en` or `ta`). If it has an RSS feed, add an `rss` entry,
  then run `uv run arappor verify-feeds`. If its robots.txt blocks automated access, add the domain to
  `no_fetch_domains`.
- **Add a keyword or place.** Edit `config/keywords.yaml`: add the term to the right topic group's list (one flat
  list per group; English and Tamil terms go in the same list) or to `locations`. Tamil terms match anywhere in the
  text; short all-caps acronyms match case-sensitively. Then run `uv run arappor rescore` so stored items are
  re-judged.
- **Change the scan schedule.** Edit `config/schedule.yaml` (`days`: numbers and/or `last`; `times`: `HH:MM` in
  Asia/Kolkata). Changing the times needs `uv run arappor schedule install`. Check it with `schedule show`; remove
  it with `schedule remove`. Installing creates Windows scheduled tasks, so ask the user first.
- **Social accounts.** X comes from last30days (`last30days-x` in `sources.yaml`). Facebook and Instagram need
  `META_PAGE_TOKEN`, `META_PAGE_ID` and `META_IG_USER_ID` in `.env` (from a Page admin). Until then they report
  `unavailable`, which is correct.
- **Rewrite one section.** Edit only that section in `issue.<lang>.json`, then `issue save` and `render`. Saving
  resets that language's copy approval, so ask for approval again.
- **Use a publisher photo.** Only with recorded permission:
  `uv run arappor image permit <image-url> --basis "<licence or written permission>" --attribution "Photo: <owner>"`.
  Then reference the article, or `img:<id>`, as `image_ref`.
- **Check status.** `uv run arappor status M` shows the approval state and the Month in Numbers.
