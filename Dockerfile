FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
# semgrep is optional: remove it here and set USE_SEMGREP=false on low-memory hosts
RUN pip install --no-cache-dir -r requirements.txt semgrep
COPY app app
ENV PORT=8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
