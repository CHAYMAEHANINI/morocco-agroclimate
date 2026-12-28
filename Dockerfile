FROM python:3.12-slim

# Needed by the rasterio wheels.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libexpat1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt requirements-dbt.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-dbt.txt

COPY ingestion ingestion
COPY dbt dbt
COPY data/reference data/reference

RUN useradd --create-home pipeline && chown -R pipeline /app
USER pipeline

ENV PYTHONUNBUFFERED=1 DO_NOT_TRACK=1
ENTRYPOINT ["python", "-m", "ingestion.src.run_pipeline"]
