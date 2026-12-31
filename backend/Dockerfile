FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY migrations ./migrations
# Par défaut : API. Le worker utilise la même image : `python -m app.worker.run`
CMD ["sh", "-c", "python -m app.db && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]
