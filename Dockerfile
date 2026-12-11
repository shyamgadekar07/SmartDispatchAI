FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py ml.py ./
COPY frontend ./frontend
RUN useradd --create-home smartdispatch && mkdir -p /app/models /app/data && chown -R smartdispatch:smartdispatch /app
USER smartdispatch
ENV SMARTDISPATCH_CLOUD=1 SMARTDISPATCH_DB=/app/data/dispatch.db
EXPOSE 10000
CMD ["sh", "-c", "exec python -m uvicorn app:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1"]
