# Translator Service (MCP)

A small [FastMCP](https://gofastmcp.com) server that the LangGraph agent (and any
other MCP client, including the `document-translator` skill's `mt.py --engine mcp`)
calls to translate text. Originally adapted from
[harsh4870/Docker-NLP](https://github.com/harsh4870/Docker-NLP); the unrelated
sentiment/NER/classification/summarization examples were removed.

## Tools

| Tool | Purpose |
|---|---|
| `translate_text(text, target_language, source_language="auto")` | Translate one string |
| `translate_batch(texts, target_language, source_language="auto")` | Translate a list of strings in one round trip |
| `detect_language(text)` | Returns `{code, name, confidence}` |
| `list_languages()` | `{English name: code}` for ~110 languages |

Languages can be given as names (`"Haitian Creole"`, case-insensitive), aliases
(`"Farsi"`, `"Mandarin"`) or codes (`"fr"`, `"zh-CN"`, `"pt-BR"`). Placeholder tokens
like `⟦3⟧` are passed through untranslated.

## Backends

- **Google Cloud Translation API** (recommended): set `GOOGLE_TRANSLATE_API_KEY`.
- **googletrans** (fallback, no key): unofficial and rate-limited; fine for demos only.

`GET /health` reports which backend is active.

## Run locally

```bash
pip install -r requirements.txt
python app.py                      # SSE transport at http://localhost:8080/sse
MCP_TRANSPORT=http python app.py   # streamable HTTP at http://localhost:8080/mcp
```

## Deploy to Cloud Run

```bash
gcloud run deploy translator-service --source . --region us-east1 --port 8080 \
  --set-env-vars MCP_TRANSPORT=sse \
  --set-secrets GOOGLE_TRANSLATE_API_KEY=translate-api-key:latest
```

Point the LangGraph backend at it with `TRANSLATOR_URL=https://<service-url>/sse`
(or `/mcp` when `MCP_TRANSPORT=http`).

> `language_mapping.py` is a copy of `skills/document-translator/scripts/doctr/langs.py`.
> Edit the skill's copy and re-copy it here.
