# Build from the REPOSITORY ROOT so the document-translator skill can be copied in:
#   docker build -f streamlit/Dockerfile -t streamlit-frontend .
#   gcloud builds submit --config streamlit/cloudbuild.yaml .
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1

# Fonts for translated PDF output; poppler + tesseract for the optional OCR of scanned PDFs
RUN apt-get update \
 && apt-get install -y --no-install-recommends fonts-dejavu-core poppler-utils tesseract-ocr \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app/streamlit
COPY streamlit/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt

COPY skills/document-translator/scripts /app/skills/document-translator/scripts
COPY streamlit/*.py ./

EXPOSE 8080
# maxUploadSize 32 MB: Cloud Run caps request bodies at 32 MiB
CMD ["streamlit", "run", "app.py", "--server.port", "8080", "--server.address", "0.0.0.0", \
     "--server.enableCORS", "false", "--server.maxUploadSize", "32"]
