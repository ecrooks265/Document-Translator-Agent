# Streamlit Frontend

Two pages, picked in the sidebar:

- **Ask about papers** – chat with the LangGraph RAG backend about uploaded PDFs, in any language.
- **Translate a document** – upload a Word, PowerPoint, Excel, PDF, Markdown, HTML, text or subtitle
  file, pick a language and download the translated file with its formatting kept. Uses the
  [document-translator skill](../skills/document-translator/SKILL.md) for file handling and either
  **Gemini** (best quality) or the repo's **translator MCP service** for the translation itself.
  Options: output format, bilingual output, style notes, terms to keep, glossary upload, reference
  lists, OCR for scanned PDFs. A quality-check summary and a preview table are shown with the result.

## Environment variables

| Variable | Used by | Example |
|---|---|---|
| `BACKEND_URL` | Ask about papers | `https://langgraph-backend-xxxx.run.app` |
| `GOOGLE_API_KEY` | Translate (Gemini engine) | secret |
| `TRANSLATOR_URL` | Translate (MCP engine) | `https://translator-service-xxxx.run.app/sse` |
| `TRANSLATE_MODEL` | Gemini model (default `gemini-3.8-flash`) | `gemini-3.5-flash-lite` |
| `TRANSLATE_MAX_WORDS` | Ask for confirmation above this size (default 60000) | `100000` |

The Translate page shows only the engines whose variables are set.

## Run locally

```bash
pip install -r streamlit/requirements.txt
cd streamlit && streamlit run app.py
```

## Build and deploy (Cloud Run)

The image is built from the **repository root** so the skill code can be copied in:

```bash
gcloud builds submit --config streamlit/cloudbuild.yaml .
gcloud run deploy streamlit-frontend \
  --image us-central1-docker.pkg.dev/$(gcloud config get-value project)/final-proj/streamlit-frontend \
  --region us-central1 --memory 2Gi --allow-unauthenticated \
  --set-env-vars "BACKEND_URL=$BACKEND_URL,TRANSLATOR_URL=$TRANSLATOR_URL" \
  --set-secrets "GOOGLE_API_KEY=google-api-key:latest"
```

Locally with Docker: `docker build -f streamlit/Dockerfile -t streamlit-frontend .` (from the repo root).

## Tests

```bash
pip install pytest && python -m pytest streamlit/tests
```
