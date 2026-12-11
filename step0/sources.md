# Step 0: where the project lives (P5.1b)

The repo is rarely the whole project. Step 0 finds every other place it lives, reads each one by the best route it
has, keeps a snapshot the readers run on, and names every gap. `workflow.md`'s **Sources** section stays the one page
with the links to all of them. No script can call a connector: you (the AI) fetch, the kit records and reads.

## 1. Say which tools you have

Run this once, with the names of the tools this session has (the whole list, as your tool list shows it):

```bash
python3 -I .kit/kit.py probe --tools "<tool1>,<tool2>,..." --complete
```

The route of each source is chosen from that list, not guessed from text.

## 2. Ask once: where does this project live?

One question to the owner (`kit.py ask --needs access`): "Besides this repo, where does the project live: documents,
sheets, drive folders, Notion pages, a Claude Project, a data store?" Write his answers, a URL or a folder each, to
`.board/sources/where.json`:

```json
{"answers": ["https://docs.google.com/document/d/...", "~/Dropbox/project-notes"]}
```

## 3. List the sources and their routes

```bash
python3 -I .kit/kit.py sources          # one line a source: its route, and each gap
```

Links found in the repo are added to his answers. Links to other people's repositories and models are cited, not
surveyed; name one in `where.json` if the project really lives there.

## 4. Read each source by its route, in this order

| Route | What you do |
|---|---|
| `connector` | Call the tool named in `via` (a Drive, Notion, Microsoft 365 or Gmail connector, the Artifact tool). Save what it returns as a file. |
| `cli` | Use the CLI named in `via` (`gh repo clone`, `hf download`). |
| `api` | The host's public HTTP API (Hugging Face's `/api/`, a git clone over https). A private repository fails here: record that as its gap. |
| `browser` | Last resort: Claude in Chrome on his computer, Playwright on the web, Antigravity's Chrome on `agy`, with the browser profile step 0 found. Save the page or the export. |
| `owner` | Nothing here can read it. The question already names what to export or share; drop his export into `.board/sources/<sid>/`. |

Save in a readable form: a Doc as Markdown or `.docx`, a Sheet as `.xlsx` or `.csv`, slides as `.pptx` or PDF, a chat as
Markdown, a page as HTML.

## 5. Record what you fetched

```bash
python3 -I .kit/kit.py sources record <sid> --route connector --version "<modified time or revision>" \
    --file <the saved file> [--file ...] [--unread "<what>: <why it could not be read>"]
```

It writes `.board/sources/<sid>/manifest.json` (origin, version, when, route, what could not be read and why) and runs
the readers on the snapshot: spreadsheets (sheets, headers, row counts, formulas reaching other files), PDF text,
slides, Word, CSV and text. A file no reader can read is a gap, never a silence.

A Claude Project is read only in part: from one chat you see its instructions and the files in that chat, never a list
of all of them. The manifest says so by itself.

## 6. The gaps go to the owner

`workflow.md`'s Sources section and step 0's confirmation question list every gap: what nothing could read, what is
not fetched yet, what was read only in part. Every source keeps its origin link, so the board points at the live file,
never only at the copy.
