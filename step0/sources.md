# Step 0: read the whole project, wherever it lives (P5.1b)

Step 0 lists where the project lives in `workflow.md` § "Sources (where this project lives)": its git remotes, the
stores it owns, the documents its files link to, and every place the owner named. Each source has a **route**, picked
in this order, and every source nothing could read is a **gap** (named in `workflow.md` and in step 0's question).

## 0. Tell step 0 what you can reach

List your own tools first (the connectors this session actually has, and a browser tool if any), then run (from
the kit's clone before install: `python3 -I scripts/step0_scan.py <project dir> ...`; once installed:
`python3 -I .kit/step0_scan.py . ...`):

    python3 -I scripts/step0_scan.py <project dir> --sources --connectors <names, comma-separated>

e.g. `--connectors google_drive,notion,claude-in-chrome`. A route names a connector only if you passed it: the six
rules of old were guesses from text; this list is the truth of this session.

## 1. Where it lives

Ask the owner once: "Where does this project live? Name every place outside this repo." Each answer is one source
(after install; before it, keep the answers for the report and add them right after):

    python3 -I .kit/kit.py carte add '{"id": "source:<short-name>", "kind": "source", "name": "<what it is>",
        "refs": {"url": "<its URL or id>"}, "check": {"probe": "Open <URL>: still where this project lives?"}}'

`workflow.md` stays the one page with the links to everyone and everything.

## 2. Read each source by its route

| Route | When | How |
|---|---|---|
| `connector` | a tool of yours reads that kind (Drive, Docs, Sheets, Notion, SharePoint, Linear, a Claude Project) | fetch with it; save the result as below |
| `export` | the project already uses a CLI or API for it | `git` / `gh` for GitHub; the Hub API (`https://huggingface.co/api/<datasets|models|spaces>/<id>`, `HF_TOKEN` for a private one) or `hf download` for Hugging Face; `gcloud` / the Drive API for Google files |
| `browser` | no connector, no export | Playwright on web, Claude in Chrome on the owner's machine, Antigravity's Chrome on `agy`, with the browser profiles step 0 found; save what the page shows |
| `owner` | nothing above reaches it | ask once, naming exactly what to export or share and where to drop it (`.board/sources/<slug>/`) |

Save each copy in a readable form into `.board/sources/<slug>/` (the slug is in the gap line):

| Source | Save as |
|---|---|
| Google Doc, Word, Notion page | Markdown (`.md`) or `.docx` |
| Google Sheet, Excel | `.xlsx` (formulas kept) or `.csv` per sheet |
| Slides | `.pptx` |
| PDF | the `.pdf` itself (its text is read with `pdftotext`) |
| A chat, a Claude Project | Markdown: its instructions and the files you can see |
| A data store (Hugging Face) | its file list and card (`README.md`), not the data |

Then record it, with what could not be read and why:

    python3 -I scripts/step0_scan.py <project dir> --record-source <slug> --origin <URL or id> --route <connector|export|browser|owner> \
        --version <its version or modified time> --unreadable "<what>: <why>"

`--unreadable` is repeatable. A Claude Project is always read in part: from one chat you see its instructions and the
files in that chat, never a list of all of them; say so. The command prints what the readers got (spreadsheet sheets,
headers, row counts and the files their formulas point to; PDF text; slide titles and text). Markdown, Word, LaTeX,
Power BI and folders are the map's readers, which run on the same folder unchanged.

## 3. Back to the source

Every source keeps its origin link: the board points at the live file, never the copy. `--check-external` asks
"changed since the snapshot?" from the version in the manifest (GitHub: the remote's HEAD; Hugging Face: the repo's
`sha`; others: a browser probe). A changed source is read again by the same route.

## 4. What the owner sees

Step 0's confirmation question names every gap: what could not be read, and what to export or share for it. A gap is
never an empty section.
