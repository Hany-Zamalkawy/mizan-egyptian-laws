FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app
WORKDIR /app
COPY requirements_api.txt ./requirements_api.txt
RUN pip install --no-cache-dir -r requirements_api.txt
RUN useradd --create-home --shell /usr/sbin/nologin appuser
COPY --chown=appuser:appuser api ./api
COPY --chown=appuser:appuser migrations ./migrations
COPY --chown=appuser:appuser Datasets ./Datasets
COPY --chown=appuser:appuser schema.sql ./schema.sql
USER appuser
CMD ["sh", "-c", "python -m api.migrate && python -m api.import_seed && uvicorn api.main:app --host 0.0.0.0 --port 8000"]
