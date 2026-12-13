# JSON files Claude writes each month

All files live in `issues/<YYYY-MM>/work/`. Every `ref` must come from `period.json`
(`a<id>` = article, `s<id>` = social post). The CLI rejects unknown refs, unknown story ids
and publisher photos used without permission. That check is what guarantees no invented sources.

## 1. stories.json  →  `arappor stories import <month>`

```json
[
  {
    "id": 1,
    "title": "Working title (internal)",
    "status": "pending | concluded | under_investigation | unresolved",
    "summary": "One or two sentences: what this story is and why it matters (internal).",
    "event_ids": [12, 40],
    "timeline": [
      {"date": "2026-11-04", "stage": "investigation", "text": "Arappor filed a complaint ...", "ref": "s31"},
      {"date": "2026-11-10", "stage": "coverage",      "text": "The Hindu reported ...",       "ref": "a210"},
      {"date": "2026-11-18", "stage": "govt_response", "text": "The Board said ...",           "ref": "a233"},
      {"date": "2026-11-25", "stage": "court",         "text": "The High Court directed ...",  "ref": "a250"}
    ]
  }
]
```

- `id`: integer you choose, unique within the month (1, 2, 3 …). Selection and issue files refer to it.
- `stage`: investigation | coverage | govt_response | court | development | status.
  The *Month in Numbers* counts `govt_response` and `court` entries dated inside the month for selected stories,
  so label them carefully.
- Timeline entries may be dated before the month (background), but those are not counted.
- Only link events into one story when the sources show they are the same issue. Write the reason in `notes.md`.

## 2. selection.json  →  `arappor select save <month>`  →  **gate 1**

```json
{
  "month": "2026-11",
  "cover_story_id": 1,
  "sections": {
    "major": [1, 3],
    "investigations": [2],
    "civic": [4, 5],
    "government": [6],
    "courts": [7],
    "watch": [8, 2]
  },
  "social_refs": ["s31", "s40", "s44"],
  "directory_refs": ["a250", "a312", "s52"]
}
```

Section keys: `major, investigations, civic, government, courts, watch`. A story may appear in `watch` as well as its
main section. Empty sections may be left out; they are not rendered. `social_refs` must be Arappor's own social posts.
`directory_refs` are the other reports worth listing in the Source Directory at the end (keep it to the month's
genuinely related coverage, typically 10–40 items; `[]` for none). They also feed the *News reports covered* count.

## 3. issue.en.json / issue.ta.json  →  `arappor issue save <month> <lang>`  →  **gate 2**

```json
{
  "month": "2026-11",
  "language": "en",
  "cover": {
    "story_id": 1,
    "kicker": "Cover story",
    "headline": "Strong editorial headline",
    "dek": "One-line standfirst under the headline",
    "intro": "Editorial introduction (2–4 short paragraphs separated by blank lines).",
    "image_ref": "s31",
    "refs": ["s31", "a210"]
  },
  "sections": [
    {
      "key": "major",
      "stories": [
        {
          "story_id": 3,
          "kicker": "Water & sewage",
          "headline": "…",
          "summary": "Two-sentence summary (used in the compact email).",
          "body": ["Background and what happened …", "Why it matters …"],
          "arappor_highlighted": "What Arappor found and did, in Arappor's voice (may be empty).",
          "media_reported": "What the press reported, attributed to each outlet (may be empty).",
          "latest": "Current status / latest development.",
          "timeline": [{"date": "2026-11-04", "text": "…", "refs": ["s31"]}],
          "image_ref": null,
          "refs": ["s31", "a210", "a233"]
        }
      ]
    }
  ],
  "social": [{"ref": "s31", "context": "One line on why this post matters."}],
  "editor_note": "Optional short note from the editor."
}
```

- `refs` (at least one per story, and at least one for the cover) become the source links, in that order.
- The file must match the approved `selection.json`: the same `cover.story_id`, each section's stories taken from that
  section's approved list, and `social` refs from `social_refs`. Each section key appears once.
- Social posts must be from Arappor's own accounts. A post by anyone else can't be shown as Arappor's, and its image
  can't be used.
- `image_ref`: `null`, a social post ref (Arappor's own media or a YouTube thumbnail), `img:<id>` for an image marked permitted,
  or an article ref **only** if that article's photo has been marked permitted (`arappor image permit`).
- The Tamil file has the same structure and the same story ids/refs. The copy is written in natural Tamil, not translated word for word.
  Quotations stay in their original language, followed by a bracketed translation marked *(translated)* / *(மொழிபெயர்ப்பு)*.
- The *Month in Numbers*, the donation appeal, the masthead and the source directory are added by the renderer. Don't write them.
