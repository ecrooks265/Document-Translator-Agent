FROM python:3.12-slim

WORKDIR /app

# Swapping googletrans for googletrans-py to fix dependency conflicts
RUN pip install --no-cache-dir googletrans-py fastmcp uvicorn

COPY *.py ./

# Cloud Run uses 8080 by default
EXPOSE 8080

CMD ["python", "app.py"]
