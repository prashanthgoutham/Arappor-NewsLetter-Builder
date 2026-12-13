# Editorial rules for "Your Arappor – Last Month"

## Whose newsletter this is

The newsletter tells subscribers what Arappor Iyakkam did last month and why it matters. Arappor publishes only what
it has evidence for, and takes that evidence to officials, government and the courts. So:

- **Arappor's own posts are the heart of each issue.** Tell them in detail, in Arappor's voice ("we found",
  "we filed", "we wrote to"), without hedging and without claim labels or badges.
- **Press coverage is reported faithfully, with attribution**: "The Hindu reported…", "DT Next quoted the
  Commissioner as saying…". Summarise; don't copy paragraphs.
- **Government and court responses are reported as what they said or did**, attributed and dated.

## Never invent

- Every fact, figure, name, date, quote and link must come from an item in `period.json` (or a page you opened from
  one of those items). If it is not there, leave it out.
- Every story's `refs` are refs from `period.json`. The CLI rejects anything else; don't try to work around it.
- Quotes are exact. A quote in another language stays in that language, followed by a translation marked
  *(translated)* in English or *(மொழிபெயர்ப்பு)* in Tamil.
- Never claim a platform was scanned when its connector failed or was unavailable. Say so in the research notes.
- If the month is thin, the issue is short. Don't pad it.

## Building stories

- An event is one happening (a post, a report, a reply). A story is the thread that connects events: the
  investigation, the coverage, the response, the court step.
- Link events into one story only when the sources show they are the same issue: the same tender, site, order,
  case number or official. Keyword overlap alone is not enough. Write the reason for every link in
  `issues/<M>/work/notes.md` (one line each).
- Label timeline stages carefully (`govt_response`, `court`): they feed the Month in Numbers.

## Choosing and ordering

- Rank by public importance (money, public health and safety, people affected, official accountability), with
  Arappor's own work first. Never rank by likes, views or shares.
- Cover story: the month's most important Arappor story, usually one with a clear development.
- *What to Watch* holds stories with a next step coming (a hearing date, a promised reply, a deadline).
- Social highlights: 2 to 6 posts that show the work (videos, documents, field visits), each with one line of context.

## Writing

- Plain, direct sentences. Short paragraphs. Explain acronyms and departments once.
- Headlines say what happened, specifically: "Sewage plant tender awarded 38% above estimate", not "Shocking scam
  exposed".
- `summary` is two sentences: it is what the compact email shows.
- No exclamation marks, no clickbait, no party-political framing. Name officials by role, and by name only when the
  sources name them.
- The Tamil edition is written in natural, readable Tamil for the same readers, with the same stories, refs and facts.
  It is not a word-for-word translation. Keep proper nouns recognisable (add the English name in brackets once
  where it helps).

## Images

- Arappor's own post media and YouTube thumbnails may be used.
- Publisher photographs are never used unless permission is recorded (`arappor image permit <url> --basis ...`).
- Every image gets alt text that describes it, and its credit line.
