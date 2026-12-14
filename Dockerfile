FROM python:3.13-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr-eng tesseract-ocr-hin tesseract-ocr && apt-get clean
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py ./
COPY templates/ templates/
COPY static/ static/
ENV BLOOM_INSTANCE_PATH=/var/data BLOOM_HTTPS=1 BLOOM_DEBUG=0 BLOOM_AI_PROVIDER=gemini PYTHONUNBUFFERED=1
CMD ["sh", "-c", "exec gunicorn wsgi:app --preload --bind 0.0.0.0:${PORT:-8080} --workers 2 --timeout 180"]
