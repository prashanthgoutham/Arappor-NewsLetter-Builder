# Your Arappor – Last Month · உங்கள் அறப்போர் – கடந்த மாதம்

Design for a reusable monthly news-intelligence and newsletter system for Arappor Iyakkam.
Date: 2026-12-14. Status: draft for approval.

## 1. Intent

Each month, Arappor Iyakkam wants a professionally edited newsletter for its subscribers. It should record:

- what Arappor did (campaigns, investigations, complaints, court cases);
- what the press reported on the subjects Arappor works on, even where Arappor has not commented;
- how each issue developed over the month (investigation → coverage → government response → court → status).

**Arappor's own posts are the heart of each issue** and are told in detail. Arappor posts only what it holds evidence for, and takes that evidence to officials, government and the courts. So the newsletter presents Arappor's findings as Arappor's findings, without hedging labels. Press coverage and official responses show how each issue moved.

It must read like investigative journalism, not a list of links. Every claim must be traceable to a retrieved source, and nothing may be invented. The newsletter also carries a donation appeal, because Arappor is funded only by ordinary citizens.

The system has to be reusable month after month, not built for a single issue.

## 2. Approaches considered

| Approach | Trade-off |
|---|---|
| **A. Claude skill + Python scripts (chosen)** | Claude (in the user's Claude Code session) does the AI work: story grouping, verification labels, writing, Tamil. This costs nothing beyond the Claude plan. Scripts do the deterministic work and run collection on a schedule without AI. last30days is designed to be agent-driven, so it fits naturally. Loses a clickable dashboard; editing happens in Claude Code. |
| B. Standalone web app | Dashboard for anyone, fully automatic. Needs its own paid LLM API key, is roughly 3× the code, and has to imitate the agent planning that last30days expects. |
| C. A + local review page later | Adds a page so staff without Claude Code can approve stories. Deferred. Nothing in A may block it: all state lives in the database and plain files, never only in conversation. |

The user chose **A**.

## 3. Goals

1. Configure sources (Arappor's social accounts, publications, keywords) in editable plain files. Claude edits them on request.
2. Collect automatically on user-defined days and times (Asia/Kolkata). Collection is incremental, with a per-source last-success timestamp, retries, rate limiting and health status.
3. Store everything in a local SQLite database, with source URL and retrieval time on every record.
4. Deduplicate items and group them into **stories**, each with a timeline and current status.
5. Have Claude pick, rank and write the stories, each with at least one source link, Arappor's own work told in detail. A human approves before rendering.
6. Render a beautiful, email-safe **English edition and Tamil edition** each month.
7. Make the email HTML easy to copy, and provide a downloadable bundle.

## 4. Non-goals and anti-goals

- **Never send email.** The system produces files; a human distributes them.
- **Never report a source as scanned when its connector failed or lacked credentials.** Show "unavailable" with the reason.
- **Never invent facts, quotes, numbers, dates or links.** Summarise press reports faithfully, keeping their meaning and attribution. Never link two stories only because they share keywords.
- **Never copy publishers' photographs into the newsletter or bundle.** (See §9.)
- **Never put secrets in code, config files tracked as content, or logs.**
- Rank by public importance, not virality.
- **Anti-goal:** a newsletter that looks polished but whose numbers or claims cannot be traced to stored records is a failure, even if everything technically runs.

## 5. Sources (verified 2026-12-13/14)

### News

| Source | Mechanism | Verified status |
|---|---|---|
| The Hindu (Chennai, Tamil Nadu) | Publisher RSS `/news/cities/chennai/feeder/default.rss`, `/news/national/tamil-nadu/feeder/default.rss` | Working, 60 items each |
| Times of India Chennai | RSS `rssfeeds/2950623.cms` | Working, 20 items |
| New Indian Express Chennai | RSS `/cities/chennai/rssfeed/?id=182&getXmlFeed=true` | Working, 40 items |
| DT Next | RSS `/stories.rss` | Working, 21 items |
| Indian Express Chennai | RSS `/section/cities/chennai/feed/` | Working, 200 items |
| The Federal | RSS `/feed` | Working, 73 items |
| The News Minute | RSS returns 1 item; robots.txt disallows user-agent "Claude" | Collect via Google News RSS only. No direct page fetching. |
| All publishers | Google News RSS per domain × keyword (`site:<domain> <term>`, `hl=en-IN&gl=IN&ceid=IN:en`) | Working, 100 items for one query. Links are Google redirect URLs and must be resolved to canonical publisher URLs. |
| Any outlet | GDELT DOC 2.0 (`mode=artlist`, `format=json`, `domainis:`, `sourcecountry:IN`, `startdatetime/enddatetime`) | Working, but hard limit of 1 request per 5 s (returns 429). Use as a backup sweep. |
| Others found during research (e.g. South First, News Today) | Added through the source registry | Registry records each source's mechanism and status. |

### Arappor's own record, courts and Tamil-language press *(builder's calls, §15)*

| Source | Mechanism |
|---|---|
| arappor.org (press releases, reports, complaints) | WordPress RSS (`/feed`) plus page metadata. Treated as a primary source for "what Arappor did". |
| Manual activity log | `notes/YYYY-MM.md`: staff list complaints filed, hearings attended and documents released, each with a link or document reference. Imported as `source_type=arappor_internal`. Citable, but labelled "Arappor record" in the newsletter. |
| Legal news (LiveLaw, Bar & Bench) | Google News RSS restricted to those domains plus Madras High Court terms. Court orders are linked when the report links them. |
| Tamil press (Hindu Tamil Thisai, Dinamani, Dinamalar, Daily Thanthi, Vikatan, Puthiya Thalaimurai) | Publisher RSS where it works, otherwise Google News RSS with `hl=ta&gl=IN&ceid=IN:ta` and Tamil keywords. Duplicate grouping across languages is done by Claude, not SimHash. |

Publisher RSS feeds are general city feeds. Items are kept only when they match the keyword dictionary (§7) or mention Arappor.

### Social (official links from arappor.org)

| Platform | Account | Mechanism | Status |
|---|---|---|---|
| X | `@Arappor` | last30days (vendored X client; cookie-based, consent already configured on this machine) | Last run found 15 X posts for "Arappor Iyakkam" |
| YouTube | `youtube.com/c/Arappor` (channel id to be confirmed; `@ArapporIyakkam` resolves to `UCBVOSJuMLdu9OlCBBJJruGw`) | Free channel RSS `youtube.com/feeds/videos.xml?channel_id=…`, plus last30days (needs yt-dlp, not installed) | RSS is keyless |
| Instagram | `@arapporiyakkam` | last30days needs `SCRAPECREATORS_API_KEY`; Meta Graph API needs a token from an account admin | Unavailable until a credential is added. Last run found 0 posts. |
| Facebook | `facebook.com/Arappor` | Not supported by last30days. Meta Graph API Page token required. | Unavailable until a Page token is added |

Every connector is an independent module with the same contract: `fetch(since, until) → items + status`. Connectors whose credentials are missing report `unavailable: <reason>`.

**last30days integration.** It is called as a subprocess (`python scripts/last30days.py "<topic>" --emit=json …`) from `~/.claude/skills/last30days`. It needs Python 3.12+. For named-entity topics it needs a `--plan` JSON. When Claude runs it during the monthly build, Claude writes the plan. Scheduled runs use a stored plan file kept in config. Its output is normalised into the same tables as everything else. Its 30-day window means scheduled scans at least every ~2 weeks are enough to avoid gaps.

## 6. Architecture

```
config/            sources.yaml, keywords.yaml, schedule.yaml, newsletter.yaml   (plain, editable)
.env               API keys/tokens (gitignored; never logged)
data/arappor.db    SQLite
scripts/           Python package: connectors, store, dedupe, render, scheduler CLI
skill/             SKILL.md (+ references) installed to ~/.claude/skills/arappor-newsletter
templates/         Email + preview templates (Jinja2), design tokens
issues/YYYY-MM/    Output per issue (see §10)
assets/            Logo and Arappor-owned images
```

Single CLI entry point (`arappor <command>`):

- `scan [--sources …] [--since …]` collects, normalises, dedupes, stores and logs.
- `health` reports per-source status, last success and last error.
- `verify-feeds` checks every configured RSS feed.
- `schedule install|remove|show` registers Windows Task Scheduler jobs from `schedule.yaml`.
- `period YYYY-MM` exports the month's candidate items and pre-clusters as JSON for Claude.
- `render YYYY-MM` produces all outputs from the approved issue JSON.
- `bundle YYYY-MM` creates a zip of the outputs.

**The skill** (`/arappor-newsletter` or "build last month's issue") guides Claude through these steps:

1. Run a fresh scan and check health.
2. Load the period export.
3. Confirm or split clusters into stories, building timelines and status.
4. Check dates, attribution and source links for each story.
5. Rank the stories, with Arappor's own work first.
6. **Gate 1:** present the story selection and section order to the user for approval and edits.
7. Write the English copy, then the Tamil edition, and render drafts.
8. **Gate 2:** the user reviews each edition's draft (preview + research notes). Edits loop back to step 7 for that section only. Each language is approved separately and recorded in `issues` (status `draft → selection_approved → copy_approved → rendered`, approver and time per language).
9. Render final outputs, then report.

The skill also covers config edits ("add a publication", "scan on the 1st and 15th"), manual scans, and regenerating one section.

## 7. Data model (SQLite)

Each table keeps the source URL and retrieval timestamp where applicable:

- `sources`: type (news/social), platform, name, mechanism, URL/handle, enabled, status, last_success_at, last_error, credentials_required.
- `scan_runs`: per run and source: started/finished, items found/new, errors (secrets redacted).
- `articles`: headline, publication, author, published_at, url, canonical_url, description, image_url (reference only), section, location, matched_keywords, content_fingerprint, retrieved_at, via (rss/gnews/gdelt/search).
- `social_posts`: platform, account, post_url, published_at, text/caption, media refs (thumbnail URL), engagement (if available), linked_urls, retrieved_at.
- `events`: a deduplicated incident grouping articles and posts as supporting sources.
- `stories`: an evolving issue spanning events, with timeline entries (date, stage: investigation, coverage, govt_response, court, development, status), status (pending, concluded, under investigation, unresolved).
- `images`: url, source, licence/permission basis, attribution, alt, caption.
- `issues`: month, language, status (draft → approved → rendered), approved_by and at, issue JSON.
- `selections`: issue, story, section, order, edited headline/summary, notes.
- `citations`: issue, item, section.

The keyword dictionary is `config/keywords.yaml`. It contains topic groups from the brief (corruption/procurement, RTI, ULBs, water/sewage/STPs, solid waste, roads/transport, lakes/wetlands, environment, health/sanitation, land/encroachment, tenders, expenditure, education, police/human rights, courts), location terms (Chennai, Tambaram and neighbouring ULBs, Tamil Nadu districts), Tamil spellings where useful, and Arappor names.

**Deduplication** happens in stages:

1. Canonical URL (resolve Google News redirects, strip tracking parameters).
2. Content fingerprint (normalised title plus SimHash over title and description).
3. Near-duplicate titles across outlets, which become one event.
4. Social posts linking to an article attach to that article's event.

The scripts produce candidate clusters. Claude confirms or rejects every cross-event link into a story, with a stated reason.

## 8. Editorial rules (enforced by the skill)

- Publication date and event date are recorded separately.
- Arappor's posts and documents are the primary account of each story and are written up in detail, in Arappor's own voice. There are no claim labels or badges.
- Press reports and official statements are summarised faithfully and attributed to the outlet or official. A court hearing's observations are described as observations, and orders as orders, in plain prose.
- "The Month in Numbers" uses only counts computed by SQL over stored records for the period.
- Every story has at least one direct source link. Quotations are copied exactly from the source text that was retrieved, or not used.
- Gaps (for example, a source that could not be reached) are listed in the research notes, not in the newsletter.

**Quotations across languages.** Quotes are kept in their original language. Where the other edition needs it, a translation follows in brackets, marked *(translated)*.

## 9. Newsletter design

**Masthead (every issue).**
- The Arappor logo (`assets/arappor-logo.webp`) sits top-left.
- Beside it is the title *Your Arappor – Last Month*, with *உங்கள் அறப்போர் – கடந்த மாதம்* as the subtitle. The Tamil edition reverses the order.
- Below the title is the month and year.
- The logo is converted to PNG for email-client compatibility.

**Sections:**

1. Cover story
2. The month in numbers
3. Major stories
4. Investigations and accountability
5. **Donation appeal**
6. Chennai and Tamil Nadu civic watch
7. Government and administration
8. Courts and legal
9. On the ground: social highlights
10. Stories to watch
11. Source directory

Empty sections are omitted, never padded.

**Donation appeal.** This is a full-width panel in Arappor red. It says that running an office, paying staff and fighting legal cases costs money. Arappor accepts donations only from ordinary people like the reader, and never from corporates or political parties. It asks readers to support the fight against corruption. A large button links to `https://donate.arappor.org` (verified, HTTP 200) with the note "takes two minutes, pay with GPay". The Tamil edition carries a natural Tamil version, not a literal translation.

**Visual system.**
- Palette from the logo: Arappor red `#A50A05`, deep red-black `#5C0603`, white, warm paper `#FAF7F2`, ink `#1A1A1A`, one muted accent for "watch" items.
- Serif headlines (Georgia fallback stack) and sans body text.
- Tamil text uses `'Noto Sans Tamil','Nirmala UI','Latha',sans-serif`.
- Generous white space, clear section kickers, date and publication labels, and dividers.

**Images.** Allowed sources, in order of preference:
1. Arappor-owned images (logo, their posts' media).
2. YouTube thumbnails via `i.ytimg.com`, linking to the video.
3. Images with an explicit permission or licence recorded in `images`.
4. Wikimedia Commons with a compatible licence.
5. Designed typographic or illustrated cards rendered as part of the newsletter.

Publisher photographs (`og:image`, RSS `media:content`) are stored as reference URLs only. They are shown in the newsletter only after the user marks a specific image as permitted. Every image has alt text, attribution, a caption and a link to its context.

**Email HTML.** Table layout, inline CSS, 600 px max width with fluid mobile behaviour, no JavaScript, no external CSS, absolute HTTPS image URLs, and bulletproof buttons. It is tested by rendering at desktop and mobile widths and run through a static email-safety check (no unsupported CSS, all images have alt text and absolute URLs, all links valid).

**Delivery: Gmail / Outlook, images on arappor.org** *(user's decision)*.
- Newsletters are sent by pasting into Gmail or Outlook, not through a mailing service. There are no merge tags. A plain footer gives the contact address and says "reply 'unsubscribe' to stop receiving". The address comes from `newsletter.yaml`.
- Images are hosted on arappor.org by the user. `newsletter.yaml` has `image_base_url`. The renderer writes all image `src` values as `image_base_url + filename`.
- Until `image_base_url` is set, drafts use local paths for preview only. A final render is refused with a clear message, because a pasted email with local images would show broken images.
- The preview page's copy button copies the **rendered** email to the clipboard as rich HTML, so it pastes into Gmail or Outlook compose with its formatting. It also offers "copy source" for editors that accept raw HTML.
- Gmail clips messages over about 102 KB, and Tamil text is three bytes per character. The renderer reports the size of each edition. If an edition is over 100 KB, it also produces `newsletter-email-compact.html`: same design, stories cut to their summary plus a "Read the full story" link to that language's full issue (`<issue_base_url>/<lang>/newsletter.html#story-N`); the user uploads the bundle's `en/` and `ta/` folders to arappor.org (`issue_base_url`). A final render that needs the compact version is refused while `issue_base_url` is empty.
- The `.eml` (CID-embedded images) remains as an Outlook-friendly alternative that needs no hosting.

## 10. Outputs per issue (`issues/YYYY-MM/`)

For each language (`en`, `ta`):

- `newsletter.html` is the email-ready version.
- `newsletter-preview.html` is the browser preview, with a "Copy HTML" button. That button is allowed only in the preview, never in the email.
- `newsletter.pdf` is rendered with headless Microsoft Edge.
- `newsletter.docx` is produced with python-docx.
- `newsletter.eml` embeds images as CID attachments.

Shared files:

- `newsletter-images/` holds images plus `attribution.json`.
- `newsletter-sources.csv` lists every article and post referenced.
- `newsletter-research.md` contains the editorial notes, verification status, contradictions and follow-ups.
- `bundle.zip` packages everything above.

## 11. Scheduling

`config/schedule.yaml` sets:
- the scan days (default 1, 5, 10, 15, 20, 25 and the last day of the month) and times, in Asia/Kolkata;
- which sources to scan (all or a selection);
- the reporting period (default: calendar month);
- `newsletter_mode: manual`.

`arappor schedule install` registers Windows Task Scheduler jobs that run `arappor scan` on those days. The last day of the month is handled by a daily job that checks whether today is month-end. Missed runs catch up through the per-source `last_success_at`.

Newsletter generation always needs Claude and a human, so it is manual. When the month ends, the scan log notes that the issue is due.

## 12. Constraints

- Windows 11, Python 3.12 (required by last30days; managed with uv), Node available.
- Secrets live in `.env`, read through environment variables, and are redacted in logs.
- Respect robots.txt and rate limits. Use a polite user-agent. Article pages are fetched only for metadata (canonical URL, title, date, description, author) from publishers whose robots.txt allows it. Full article text is never redistributed.
- No LLM API key is required. The AI work happens in Claude Code.

## 13. Decided by the user

- Approach A (Claude skill + scripts).
- Name: *Your Arappor – Last Month* / *உங்கள் அறப்போர் – கடந்த மாதம்*, with the logo top-left in every issue.
- The donation appeal goes midway through, linking to donate.arappor.org.
- English and Tamil versions.
- Outputs include HTML, PDF and DOCX.
- Sent via Gmail / Outlook directly. Images are hosted on arappor.org, and the user supplies the base link later.
- The first issue covers **November 2026**. News is back-filled with Google News and GDELT date-range searches. X and YouTube coverage for early November will be partial, and the issue and research notes say so.

## 14. Left to the builder

- Library choices (feedparser, httpx, Jinja2, python-docx, premailer or hand-inlined CSS), module layout, and SimHash thresholds.
- Exact visual details within §9.
- Test strategy. Tests must cover connectors (using recorded real feed samples), dedup, clustering, rendering, email-safety checks, scheduling and the month-in-numbers SQL.
- How the Copy-HTML button and bundle are presented.

## 15. Calls made by the builder (for the user to check)

1. **Extra sources:** arappor.org's own feed, a manual monthly activity file (`notes/YYYY-MM.md`), legal news (LiveLaw, Bar & Bench), and the main Tamil-language papers.
2. **Quotes stay in their original language**, followed by a bracketed translation marked *(translated)*.
3. **Two approval gates:** story selection first, then the finished copy, approved separately for each language.
4. **Footer wording** "reply 'unsubscribe' to stop receiving", plus a contact address set in config.
5. **Compact email** with links to the full online issue, produced only when an edition exceeds Gmail's ~100 KB limit.
6. **One-off back-collection** for November 2026.

*(User decision, 2026-12-14: no claim labels or badges. Arappor posts only what it holds evidence for, so its findings are presented as its findings; see §1 and §8.)*
