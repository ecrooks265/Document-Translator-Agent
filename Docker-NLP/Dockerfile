FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py language_mapping.py ./

# Cloud Run uses 8080 by default. Set MCP_TRANSPORT=http to serve streamable HTTP at /mcp.
EXPOSE 8080

CMD ["python", "app.py"]
