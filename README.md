[![Review Assignment Due Date](https://classroom.github.com/assets/deadline-readme-button-22041afd0340ce965d47ae6ef1cefeee28c7c493a6346c4f15d667ab976d596c.svg)](https://classroom.github.com/a/H1My89Vo)

## *Authors: Dylan Timbrook, Evan Crooks*
# Overview:
A Project designed to implement document translation and conversation through in Google Cloud environment using ...  
- Streamlit : Frontend UI with two pages: uploading/indexing documents and asking questions, and **translating whole documents** (Word, PowerPoint, Excel, PDF, Markdown, HTML, subtitles) with their formatting kept (see [streamlit/ReadMe.md](streamlit/ReadMe.md))
- Langgraph : Backend to build state graph, processes queries and returns responses. Uses ReAcT tool pattern
  - embeds and indexes documents using HNSW algorithm with COSINE similarity
  - implements thread_ids for session memory
  - utilizes Gemini 2.5 and google's embeddings-model-001
- Translator Service : Adapted from [Harsh-4870's](https://github.com/harsh4870/Docker-NLP) NLP, serving as an API endpoint for langgraph to use as MCP tool (see [Docker-NLP/README.md](Docker-NLP/README.md))
- Milvus : Data Collection Store to store indexed documents
- **Document Translator skill** ([skills/document-translator](skills/document-translator/SKILL.md)) : a standalone, format-preserving document translator that Claude (or any agent) can use without the cloud stack

# Document Translator Skill

**Demo (26 s):** translating a Word report into Spanish in the Streamlit app, then the original and the translation side by side in Word.

[![Translate-a-document demo: English and Spanish Word documents side by side](screenshots/translate-demo.png)](Demo-Translate-Docx.mp4)

[▶ Watch Demo-Translate-Docx.mp4](Demo-Translate-Docx.mp4) · Try it yourself: [examples/README.md](examples/README.md)

`skills/document-translator/` packages whole-document translation as an [Agent Skill](https://docs.claude.com/en/docs/agents-and-tools/agent-skills/overview): a `SKILL.md` with the workflow plus Python scripts that do the parts a language model shouldn't (parsing files, protecting code/URLs, validating, re-assembling).

| Formats | What is kept |
|---|---|
| `.docx` `.pptx` `.xlsx` | styles, bold/italic/link runs, tables, headers/footers, footnotes, speaker notes, images, formulas |
| `.md` `.html` `.txt` | code blocks, inline code, link targets, math, markup, scripts |
| `.srt` `.vtt` | numbering, timings, styling tags |
| `.pdf` (incl. two-column papers, OCR for scans) | headings/paragraphs/lists, re-typeset to `.docx`/`.pdf`/`.html`/`.md` |

```bash
cd skills/document-translator
pip install -r requirements.txt
python3 scripts/extract.py paper.pdf -o work/paper.json --target Spanish      # 1. segments + protected spans
python3 scripts/segtool.py next work/paper.json                               # 2. batch to translate (JSON)
python3 scripts/segtool.py apply work/paper.json batch.json                   #    store + validate translations
python3 scripts/check.py work/paper.json                                      # 3. QA (tokens, numbers, glossary)
python3 scripts/rebuild.py work/paper.json paper.es.docx [--bilingual]        # 4. write the translated file
```

The same code powers the Streamlit **Translate a document** page through `doctr.pipeline`, which runs a whole document through any LLM (`pipeline.llm_translator(complete_fn)`) with validation and automatic retries.

Also: glossaries and do-not-translate terms, translation memory, XLIFF/CSV export for human translators, bilingual side-by-side output, reference lists left untouched, optional machine translation (`mt.py --engine deepl|google|libre|argos|mcp`, where `mcp` uses this repo's translator service), and chrF scoring (`score.py`).
To install it in the Claude app, zip the `document-translator` folder (the folder itself at the root of the zip) and upload it under *Customize → Skills → + → Create skill → Upload a skill* ([help article](https://support.claude.com/en/articles/12512180-use-skills-in-claude)). For Claude Code, copy the folder to `~/.claude/skills/document-translator/`.

Tests: `cd skills/document-translator && pip install pytest && python3 -m pytest tests`

# Configuration
All secrets and endpoints come from environment variables. Copy [.env.example](.env.example) to `.env` (git-ignored) and fill it in. Nothing should be hard-coded in source files.

> **Security note:** an earlier commit of `indexing.py` contained a Google API key. Removing it from the file does not remove it from git history, so that key must be **revoked** in the Google Cloud console and replaced.


# Milvus GKE
download folder from - [Milvus-GKE](https://github.com/14-825-GenAI-and-LLM/rag-system-on-gke/tree/main/milvus-gke) 
Upload to GKE, navigate to folder and run `terraform apply`, following prompts  
To see services:  
- `kubectl get pods` - get running pods in namespace  
- `kubectl get services` - list all services  
- `kubectl get service milvus-gke` - the service terraform creates  
* Helpful Hint : Resize cluster to 0 nodes to avoid having to run terraform destroy to bring down costs when not using * (will still use persistent disk space)  
# Deploying on GKE
1. Translator Service (navigate to Dockerfile directory first)  
- To stop a running container: `docker stop brave_leakey ` where brave_leakey is the container name (list containers with `docker ps`)  
- Deploy: ``` gcloud run deploy translator-service   --source .   --platform managed   --region us-east1   --allow-unauthenticated   --port 8080 ```  
- Optional: `--set-env-vars MCP_TRANSPORT=http` serves streamable HTTP at `/mcp` (default is SSE at `/sse`); set `GOOGLE_TRANSLATE_API_KEY` to use the official Cloud Translation API instead of the unofficial `googletrans` client  
2. Langgraph (navigate to Dockerfile directory first)  
- Build Image ```gcloud builds submit --tag us-central1-docker.pkg.dev/$(gcloud config get-value project)/final-proj/langgraph-backend .```
- Deploy ```gcloud run deploy langgraph-backend    --image us-central1-docker.pkg.dev/cmu-gen-ai/final-proj/langgraph-backend    --region us-central1    --memory 4Gi    --cpu 2    --cpu-boost    --port 8000    --env-vars-file .env    --allow-unauthenticated```
3. Streamlit Frontend (run from the **repository root**: the image also contains the document-translator skill)
- set the env var BACKEND_URL to match Langgraph Service URL` BACKEND_URL=$(gcloud run services describe langgraph-backend --format='value(status.url)' --region us-central1) `  
- (optional, for the Translate page) `TRANSLATOR_URL=$(gcloud run services describe translator-service --format='value(status.url)' --region us-east1)/sse` and a `google-api-key` secret in Secret Manager for Gemini
- Build image ```gcloud builds submit --config streamlit/cloudbuild.yaml . ```  
- Deploy ``` gcloud run deploy streamlit-frontend   --image us-central1-docker.pkg.dev/cmu-gen-ai/final-proj/streamlit-frontend   --region us-central1   --memory 2Gi   --set-env-vars "BACKEND_URL=$BACKEND_URL,TRANSLATOR_URL=$TRANSLATOR_URL"   --set-secrets "GOOGLE_API_KEY=google-api-key:latest"   --allow-unauthenticated ```  

# Tests
- LangGraph backend (offline, Milvus and Gemini are faked): `cd langgraph && pip install -r requirements.txt pytest anyio && PYTHONPATH=src pytest tests` (the integration test runs only when `GOOGLE_API_KEY` and a reachable `MILVUS_URI` are set)
- Document translator skill: see above
- Streamlit app (AppTest, fake translation engine): `pip install -r streamlit/requirements.txt pytest && python -m pytest streamlit/tests`

# Recent Changes
- Agent: retrieval uses the latest *user* question (not the tool output), happens once per question, and the final formatting step now receives the retrieved context and the list of allowed sources, so references can only cite papers that were actually retrieved (addresses limitation 1 below)
- Uploaded PDFs are indexed once (deduplicated in Streamlit and per thread in the backend) instead of on every message; scanned PDFs with no text are skipped with a warning
- Translator service: language names are matched case-insensitively with aliases and codes (e.g. "Haitian Creole", "Farsi", "zh-TW" now work), new `translate_batch`, `detect_language`, `list_languages` tools, optional Cloud Translation backend, `/health`, streamable-HTTP transport; unused NLP examples removed
- Backend errors no longer return stack traces to clients; requests without a `thread_id` get a fresh one instead of a shared "default-session"
- Hard-coded API key and Milvus/translator addresses replaced by environment variables (`.env.example`)

- Streamlit: new **Translate a document** page (Gemini or translator-service engine, bilingual output, glossary, OCR, quality check, download); the image is now built from the repo root with `streamlit/cloudbuild.yaml`

# Assessment and Limitations  
1. the ReAcT pipeline we implemented tends to result in unintended attributions in referencing sources. Gemini appears to inject its' own sources, or improperly attribute irrelevant sources when there is a lack of data in the data store. Having a larger, robust data store coupled with improved prompt engineering would mitigate this issue
2. The translator service with FastMCP made our overall query time for translation significantly faster than a simple use of an LLM to translate a response without use of a tool
3. When data exists in the data store, or a response within the session matches something the user is asking about, the state graph makes it incredibly easy to return a response with minimum modification and high consistency
4. For scalable production applications - we would want to implement long-term memory, and authentication at every stage. The current dev implementation is not secure and could not be deployed in production safely. Implementing OAuth, firewalling, and auto scaling of the Streamlit/Langgraph applications would be beneficial
   - We could also explore implementing different versions of this stack for differently authenticated users, giving certain users access to more robustly indexed data, or specific data stores associated with their accounts in some kind of subscription based model to enable data sandboxing. This would involve implementing LLM-Guard or something similar to enforce data privacy and prevent unauthorized accesses
# Assumptions
- Cannot simply ask to summarize a document reliably. The application relies on the user asking a meaningful question about the data they submit. Adding sentiment analysis, or text summarization would better facilitate this goal.
- We are not using LLM-Guard so the assumption is that users are not employing any type of prompt engineering
- We assume ...
  - that the user selects the right category for the question
  - that a PDF is able to be parsed, and that all research documents are available as PDF files
  - there is enough data in the vector store to answer a specific question
# Trade-Offs
- Langgraph is open source and has some outdated documentation. It was difficult to implement at first, and varies greatly in implementation based on python version and packages imported.
- Streamlit can be limiting in scope of UI features on its' own. A more robust application might include other features, or use an iframed streamlit chat application inside another, more robust web app 

# System Architecture Diagram:
![system architecture diagram](./system-architecture-diagram.png)
(illustrated w/ https://draw.io/)

# Indexing Algorithm Comparison
![system architecture diagram](./system-architecture-diagram.png)
(illustrated w/ https://draw.io/)

# License
MIT, see [LICENSE](LICENSE). The document-translator skill is also listed on [Agensi](https://www.agensi.io) as **format-preserving-translator**.
