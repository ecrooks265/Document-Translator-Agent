# Demo: translating a document

Sample files for a short screen recording of the **Translate a document** page.
The finished recording is [`../Demo-Translate-Docx.mp4`](../Demo-Translate-Docx.mp4).

| File | What it shows |
|---|---|
| `quarterly-update.docx` | Title, header, bold runs inside sentences, a hyperlink, bullet list, table with numbers, an e-mail address |
| `glossary-es.csv` | Glossary for Spanish (`customer churn → tasa de abandono`, …) |
| `../data/O3.pdf` | A real paper for the PDF path (two-column, references left untranslated) |

## 1. Start the app

You need Python 3.10+ and a Gemini API key from Google AI Studio (use a **new** key; the old ones were in git history).

A **free-tier key is fine.** The demo scripts default to `gemini-3.5-flash-lite`, whose free daily quota is far
larger than `gemini-3.8-flash`'s; per-minute limits are retried automatically. Use `TRANSLATE_MODEL=gemini-3.8-flash`
for the final take if you want the stronger model. Free-tier prompts may be used by Google to improve its products,
so only translate documents you're happy to share (the sample files are fine).

**WSL / Linux / macOS**

```bash
sudo apt install python3-venv python3-pip fonts-dejavu-core   # WSL/Ubuntu, first time only
bash examples/run-demo.sh                  # add --with-service for the 2nd engine
```

The script installs into `~/.venvs/doc-translator`, asks for the key with hidden input, checks it with one
Gemini call, and starts the app at http://localhost:8501 (open it in your Windows browser; WSL forwards localhost).

**Windows PowerShell**

```powershell
powershell -ExecutionPolicy Bypass -File examples\run-demo.ps1   # add -WithTranslatorService for the 2nd engine
```

## 2. Recording script (about 2–3 minutes)

1. **Intro**: the app has two modes in the sidebar; switch to *Translate a document*.
2. **Upload** `examples/quarterly-update.docx`. Point at the size preview (segments, words).
3. **Options**: *Translate into* **Spanish**, *Output* **Same format (keeps layout)**, engine **Gemini**.
   Open *Terminology and style*: style notes `formal business tone`, keep unchanged `Acme Atlas`,
   glossary `examples/glossary-es.csv`.
4. Click **Translate** and let the progress bar run.
5. Open *Preview* to show original and Spanish side by side (glossary terms used, `Acme Atlas` kept).
6. **Download** `quarterly-update.es.docx` and open it in Word next to the original: same title style, header,
   bold words still bold (in the right place after reordering), link still clickable, table and numbers intact.
7. *Optional*: tick **Bilingual** and translate again to show the paragraph-by-paragraph version.
8. *Optional PDF*: upload `data/O3.pdf`, output **Word (.docx)**; point out the note that reference
   entries are kept as-is and that the PDF is re-typeset (not a facsimile).

Tip: start a run once before recording so Gemini is warmed up and you know the timing.

## 3. Same thing with Claude (the skill)

Claude Code: copy `skills/document-translator` to `%USERPROFILE%\.claude\skills\document-translator`
(`~/.claude/skills/...` on macOS/Linux), open Claude Code in this repo and ask:

> Translate examples/quarterly-update.docx into French, keep "Acme Atlas" unchanged, formal tone.

Claude app: zip the `document-translator` folder, upload it under *Customize → Skills*, attach the .docx and ask the same.

## Troubleshooting

| Symptom | Fix |
|---|---|
| "No translation engine is configured" | `GOOGLE_API_KEY` isn't set in the shell that started Streamlit |
| `404 … model … not found` | Set `TRANSLATE_MODEL` to another current model and restart |
| "daily quota … used up" | Free-tier requests per day ran out for that model; switch model or wait until midnight Pacific |
| Script blocked by execution policy | Use the `powershell -ExecutionPolicy Bypass -File …` form above |
| Translator service engine fails | It uses the unofficial googletrans client; retry, or set `GOOGLE_TRANSLATE_API_KEY` |
