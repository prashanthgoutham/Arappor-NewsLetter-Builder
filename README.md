# Your Arappor – Last Month

Arappor Iyakkam's monthly English and Tamil newsletter (உங்கள் அறப்போர் – கடந்த மாதம்), built with Claude Code.

- The `arappor` command collects news and social posts, stores them in SQLite, checks what Claude writes against
  what was collected, and renders the outputs.
- Claude (through the `arappor-newsletter` skill) does the reading, story-building and writing.
- A person approves the story selection and each edition before anything final is produced.
- Nothing is emailed automatically.

## Setup

1. Install [uv](https://docs.astral.sh/uv/). Then, in this folder:
   ```powershell
   uv sync
   ```
2. Install the Claude skill:
   ```powershell
   uv run arappor skill install
   ```
3. Optional keys go in `.env` (copy `.env.example`; never commit it):

   | Key | What it enables |
   |---|---|
   | `META_PAGE_TOKEN`, `META_PAGE_ID` | Arappor's Facebook page posts (a Page access token from a Page admin) |
   | `META_IG_USER_ID` | Arappor's Instagram posts (the professional account linked to the page) |
   | `SCRAPECREATORS_API_KEY` | Extra social coverage through last30days (optional) |

   Without them, Facebook and Instagram show as **unavailable** in `arappor health`. That is reported honestly, never
   hidden.
4. Social discovery for X uses the [last30days](https://github.com/mvanhorn/last30days-skill) skill, installed at
   `~/.claude/skills/last30days`.
5. Microsoft Edge is used to make the PDFs.

## The monthly routine

After the month ends, open Claude Code in this folder and ask: **"Build last month's Arappor newsletter."** The skill
then:

1. Collects the month: `arappor backfill YYYY-MM`, the X and YouTube scans, then `arappor health`.
2. Exports the items (`arappor period`), reads them, groups them into stories and picks the issue.
3. **Gate 1:** shows you the selection. Nothing is written until you approve.
4. Writes both editions and renders drafts: `issues/YYYY-MM/en|ta/newsletter-preview.html`, plus PDF, DOCX and EML.
5. **Gate 2:** you approve each language.
6. Asks for the arappor.org folder where you uploaded `issues/YYYY-MM/newsletter-images/`, then makes the final
   render and `bundle.zip`.

To send it, open `newsletter-preview.html`, click **Copy newsletter**, and paste into a new Gmail or Outlook message.
You can also open `newsletter.eml` in Outlook, where the images are embedded.

## Scheduled scans

`config/schedule.yaml` sets the scan days (for example `1, 5, 10, 15, 20, 25, last`) and times (Asia/Kolkata). To
install them as Windows scheduled tasks:

```powershell
uv run arappor schedule install
```

Check them with `uv run arappor schedule show`. Logs go to `data/logs/scheduled-scan.log`. On the last day of the
month, the log reminds you that the issue is due.

## Configuration

| File | What it holds |
|---|---|
| `config/sources.yaml` | Feeds, Google News publishers (English and Tamil), GDELT, YouTube, X, Meta |
| `config/keywords.yaml` | Topic keywords in English and Tamil, Arappor's names, and places |
| `config/newsletter.yaml` | Titles, the donation appeal, section names, all edition strings, and `image_base_url` |

## Commands

```
arappor scan | backfill M | import-last30days FILE | health | verify-feeds | items --month M
arappor period M | stories import M | select save M | issue save M en|ta
arappor approve M --stage selection|copy [--lang en|ta] --by NAME | status M
arappor render M [--lang en|ta] [--final] | bundle M | image permit URL --basis ... --attribution ...
arappor schedule install|remove|show | skill install
```

## Tests

```powershell
uv run pytest -q
```
