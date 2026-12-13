FROM python:3.13-slim

# System packages: Tesseract OCR engine + fonts used by the sample generator.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng fonts-dejavu-core libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/opt/hf-cache

WORKDIR /app

COPY requirements.txt requirements-dev.txt requirements-ml.txt ./
RUN pip install --default-timeout=120 --retries 10 --resume-retries 30 -r requirements-dev.txt

# Semantic-search model. Set WITH_EMBEDDINGS=false for a smaller image that uses the
# hashing embedder instead (EMBEDDING_PROVIDER=hash).
ARG WITH_EMBEDDINGS=true
RUN if [ "$WITH_EMBEDDINGS" = "true" ]; then \
        pip install torch --index-url https://download.pytorch.org/whl/cpu \
        && pip install -r requirements-ml.txt \
        && python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')"; \
    fi

COPY . .

RUN useradd --create-home appuser && mkdir -p /data/uploads && chown -R appuser /data /app
USER appuser

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
