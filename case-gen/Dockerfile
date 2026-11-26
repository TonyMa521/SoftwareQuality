FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=Asia/Shanghai

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY domain ./domain
COPY infrastructure ./infrastructure
COPY config.example.yaml ./config.example.yaml
COPY config.docker.yaml ./config.docker.yaml
COPY cursor_workspace ./cursor_workspace

RUN mkdir -p /data /workspace /output

EXPOSE 8010
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8010", "--workers", "1"]
