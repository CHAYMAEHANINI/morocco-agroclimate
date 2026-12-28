# 🌦️ Morocco AgroClimate Intelligence Platform

**An End-to-End Data Engineering Platform for Climate Data Ingestion, Geospatial Quality Control, and Agricultural Climate Intelligence in Morocco.**

[![CI](https://github.com/CHAYMAEHANINI/morocco-agroclimate/actions/workflows/ci.yml/badge.svg)](https://github.com/CHAYMAEHANINI/morocco-agroclimate/actions/workflows/ci.yml)
![Project Status](https://img.shields.io/badge/Status-In%20Progress-orange)
![Python](https://img.shields.io/badge/Python-3.12-blue?logo=python&logoColor=white)
![Google Cloud](https://img.shields.io/badge/Google%20Cloud-GCP-4285F4?logo=googlecloud&logoColor=white)
![Terraform](https://img.shields.io/badge/IaC-Terraform-844FBA?logo=terraform&logoColor=white)
![BigQuery](https://img.shields.io/badge/Data%20Warehouse-BigQuery-4285F4?logo=googlebigquery&logoColor=white)

---

## 📌 Project Overview

The **Morocco AgroClimate Intelligence Platform** is a Data Engineering project designed to build a reliable cloud-based data platform for collecting, storing, validating, and preparing climate data relevant to agriculture in Morocco.

The project uses daily rainfall observations from **CHIRPS v3.0**, processes geospatial data using Python, and stores raw datasets in Google Cloud Storage.

It follows a layered data architecture, with BigQuery datasets designed for analytical processing and future integration with data transformation and visualization tools.

### 🎯 Objectives

- Build an automated batch ingestion pipeline for daily rainfall data.
- Develop a scalable cloud-based data lake on Google Cloud Platform.
- Implement data integrity, validation, and ingestion traceability.
- Apply geospatial quality checks using Morocco's administrative boundary.
- Provision cloud infrastructure using Infrastructure as Code.
- Prepare clean and structured climate data for future analytical use cases.

---

## 🏗️ Technical Architecture

The platform follows a layered Data Engineering architecture, from external climate data sources to analytical consumption.

![Morocco AgroClimate Technical Architecture](docs/architecture/Morocco%20AgroClimate%20Intelligence%20Architecture.png)

### Architecture Layers

| Layer | Technology | Responsibility |
|---|---|---|
| Data Sources | CHIRPS v3.0, geoBoundaries | Rainfall and geographic boundary data |
| Ingestion | Python, Requests | Batch extraction and downloading |
| Data Validation | Rasterio, SHA-256 | Raster validation and integrity checks |
| Data Lake | Google Cloud Storage | Bronze storage for raw GeoTIFF files |
| Data Warehouse | BigQuery | RAW, STAGING, and MARTS datasets |
| Infrastructure | Terraform | GCP resource provisioning |
| Transformation | dbt | Planned SQL transformations and testing |
| Orchestration | To be decided | Planned |
| Visualization | Power BI / Looker Studio | Planned analytical dashboards |

---

## 🌧️ Data Sources

### 1. CHIRPS v3.0 – Daily Rainfall

The primary dataset is **CHIRPS v3.0 Daily RNL**, providing daily rainfall data in GeoTIFF format.

| Attribute | Value |
|---|---|
| Dataset | CHIRPS v3.0 |
| Product | RNL |
| Data type | Daily precipitation |
| Format | GeoTIFF |
| Spatial reference | EPSG:4326 |
| Resolution | 0.05° |
| Historical period | 2024-01-01 to 2025-12-31 |
| Expected observations | 731 daily files |

Source: [CHIRPS Climate Hazards Center](https://www.chc.ucsb.edu/data/chirps3)

### 2. geoBoundaries – Morocco Administrative Boundary

The project uses a Morocco ADM0 GeoJSON boundary to identify raster pixels located within the selected Morocco geographic polygon.

Source: [geoBoundaries](https://www.geoboundaries.org/)

---

## ⚙️ Data Ingestion Pipeline

The ingestion pipeline is implemented in Python and supports both single-date and batch processing.

**Main processing steps:**

1. Generate the source URL for the requested date.
2. Download the CHIRPS GeoTIFF using HTTP requests.
3. Validate the downloaded raster using Rasterio.
4. Calculate the file's SHA-256 checksum.
5. Upload the file to Google Cloud Storage.
6. Verify the uploaded object's size and checksum metadata.
7. Record ingestion details in a CSV manifest.
8. Remove temporary local files after processing.

### Key Engineering Features

| Feature | Implementation |
|---|---|
| Batch ingestion | Configurable date range |
| Retry mechanism | HTTP 429, 5xx and network error handling |
| Raster validation | GeoTIFF format, dimensions, bands and CRS |
| Data integrity | SHA-256 checksum |
| Idempotency | GCS create-only upload using generation preconditions |
| Upload verification | Object size and checksum metadata |
| Traceability | Date-level CSV ingestion manifest |
| Disk optimization | Temporary local staging, one file at a time |

### GCS Bronze Data Organization

Raw files are organized using a date-based object structure:

```text
gs://morocco-agroclimate-datalake-2026/
└── bronze/
    └── chirps/
        └── version=3.0/
            └── product=rnl/
                └── year=2024/
                    └── month=11/
                        └── day=27/
                            └── chirps-v3.0.rnl.2024.11.27.tif
```

This structure provides logical organization and simplifies date-based retrieval.

---

## 🔍 Data Quality & Geospatial Validation

A dedicated Python quality audit validates the downloaded CHIRPS raster data and checks the geographic area of interest.

**Implemented validation checks:**

- GeoTIFF file integrity.
- Raster dimensions and coordinate reference system.
- Single-band validation.
- Missing and invalid pixel detection.
- NaN and infinite value detection.
- Negative rainfall value detection.
- Morocco polygon masking using geoBoundaries.
- Pixel-count reconciliation.
- Date-level quality audit reporting.

### Morocco Spatial Mask

The project uses `rasterio.features.geometry_mask()` to select pixels whose centers fall inside the Morocco boundary.

The selected mask contains **25,398 raster pixels**.

Missing-value sentinel values (`-9999`) are handled explicitly and are not interpreted as zero rainfall.

Run the audit (the end date is exclusive). Rasters not found locally are read from GCS:

```powershell
python -m ingestion.src.chirps_quality_audit --start-date 2024-01-01 --end-date 2024-01-04
```

Quality reports are stored locally in:

```text
data/local/silver/chirps/quality_audit.csv
```

---

## ☁️ Google Cloud Platform Infrastructure

The cloud infrastructure is provisioned using Terraform.

### GCP Resources

| Resource | Configuration |
|---|---|
| GCP Project | morocco-agroclimate-2026 |
| Cloud Storage Bucket | morocco-agroclimate-datalake-2026 |
| Region | europe-west1 |
| Storage Class | STANDARD |
| BigQuery Dataset | raw |
| BigQuery Dataset | staging |
| BigQuery Dataset | marts |
| Service Account | agroclimate-pipeline |

### Infrastructure as Code

Terraform manages the cloud infrastructure, making resource configuration reproducible and easier to maintain.

Infrastructure components include:

- Google Cloud Storage bucket.
- BigQuery datasets.
- Dedicated service account.
- Cloud resource configuration and labels.

---

## 🧰 Technology Stack

| Category | Technologies |
|---|---|
| Programming | Python 3.12 |
| HTTP Ingestion | Requests |
| Geospatial Processing | Rasterio, GeoJSON |
| Data Integrity | SHA-256, hashlib |
| Cloud Platform | Google Cloud Platform |
| Data Lake | Google Cloud Storage |
| Data Warehouse | BigQuery |
| Infrastructure as Code | Terraform |
| Configuration | Python-dotenv |
| Version Control | Git, GitHub |
| Planned Transformation | dbt |
| Planned Visualization | Power BI / Looker Studio |

---

## 🚀 Getting Started

### Prerequisites

- Python 3.12
- Git
- Google Cloud SDK
- A configured Google Cloud project with billing enabled.
- Appropriate Google Cloud IAM permissions.

### 1. Clone the repository

```bash
git clone https://github.com/CHAYMAEHANINI/morocco-agroclimate.git

cd morocco-agroclimate
```

### 2. Install dependencies

```powershell
python -m pip install -r requirements.txt
```

### 3. Configure environment variables

Create a `.env` file using `.env.example` as a reference.

Required variables:

```env
PROJECT_NAME=Morocco AgroClimate
ENVIRONMENT=dev

GCP_PROJECT_ID=morocco-agroclimate-2026
GCS_BUCKET_NAME=morocco-agroclimate-datalake-2026
GCP_REGION=europe-west1

CHIRPS_VERSION=3.0
CHIRPS_PRODUCT=rnl
CHIRPS_DATA_DATE=2024-01-15

CHIRPS_BASE_URL=https://data.chc.ucsb.edu/products/CHIRPS/v3.0/daily/final/rnl
```

**Important:** Never commit `.env` files, credentials, or service account private keys to GitHub.

### 4. Authenticate with Google Cloud

```powershell
gcloud auth application-default login

gcloud config set project morocco-agroclimate-2026
```

### 5. Run a single-date ingestion

```powershell
python -m ingestion.src.chirps_to_bronze --date 2024-11-27
```

### 6. Run a batch ingestion

The end date is exclusive.

```powershell
python -m ingestion.src.chirps_to_bronze --start-date 2024-01-01 --end-date 2024-02-01
```

### 7. Execute a dry run

Preview the requested dates without downloading or uploading files:

```powershell
python -m ingestion.src.chirps_to_bronze --start-date 2024-01-01 --end-date 2024-02-01 --dry-run
```

### 8. Run the tests

The tests run offline, without a Google Cloud account:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest
```

### 9. Load daily statistics into BigQuery

Computes Morocco rainfall statistics from the Bronze rasters and merges them into `raw.chirps_daily_morocco`, one row per date. Dates already loaded are skipped unless `--force` is given.

```powershell
python -m ingestion.src.chirps_to_bigquery --start-date 2024-01-01 --end-date 2024-01-04
```

### 10. Build the Silver and Gold layers with dbt

| Layer | Location | Content |
|---|---|---|
| Bronze | GCS `bronze/` | Original CHIRPS GeoTIFF files |
| Raw | BigQuery `raw` | Daily Morocco statistics computed by Python |
| Silver | BigQuery `staging` | `stg_chirps_daily` |
| Gold | BigQuery `marts` | `mart_rainfall_daily`, `mart_rainfall_monthly`, `mart_rainfall_annual` |

dbt is best installed in its own virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dbt.txt
cd dbt
dbt build --profiles-dir .
```

### 11. Regional analysis

Computes the same statistics for each of the 12 regions, using the geoBoundaries ADM1 file, and merges them into `raw.chirps_daily_regions`. dbt then builds the monthly and annual regional marts.

```powershell
python -m ingestion.src.chirps_regions_to_bigquery --start-date 2024-01-01 --end-date 2026-01-01
cd dbt
dbt build --profiles-dir .
```

Boundaries: [geoBoundaries](https://www.geoboundaries.org/) gbOpen, MAR ADM1.

---

## 📊 Project Status

| Component | Status |
|---|---|
| CHIRPS data source integration | ✅ Implemented |
| Python batch ingestion | ✅ Implemented |
| Temporary local staging | ✅ Implemented |
| GCS Bronze data lake | ✅ Implemented |
| SHA-256 integrity checks | ✅ Implemented |
| CSV ingestion manifest | ✅ Implemented |
| Raster validation | ✅ Implemented |
| Morocco geospatial quality audit | ✅ Implemented locally |
| Terraform infrastructure | ✅ Provisioned |
| BigQuery RAW / STAGING / MARTS datasets | ✅ Created |
| BigQuery transformation pipeline | 🔄 Planned |
| dbt models and tests | 🔄 Planned |
| Workflow orchestration | 🔄 Under evaluation |
| Power BI / Looker Studio dashboards | 🔄 Planned |

---

## 🗺️ Roadmap

- [x] Configure GCP project and cloud infrastructure.
- [x] Integrate CHIRPS v3.0 daily rainfall data.
- [x] Implement Python batch ingestion.
- [x] Implement GCS Bronze storage.
- [x] Add SHA-256 integrity verification.
- [x] Implement ingestion manifest and retry handling.
- [x] Develop Morocco-specific geospatial quality audit.
- [ ] Complete historical ingestion for the full 2024–2025 period.
- [ ] Develop BigQuery staging and analytical transformations.
- [ ] Integrate dbt for modular SQL models and data tests.
- [ ] Implement workflow orchestration.
- [ ] Build rainfall analytics dashboards.

---

## 💡 Expected Analytical Use Cases

Once the analytical layers are completed, the platform will support:

- Daily, monthly, and annual rainfall analysis.
- Geographic rainfall distribution across Morocco.
- Regional precipitation comparisons.
- Historical rainfall trend analysis.
- Preparation of climate indicators for agricultural analysis.

---

## 👩‍💻 Author

**Chaymae Hanini**

Master's Student – Big Data & Smart Systems

Aspiring Data Engineer | Interested in Cloud Data Platforms, Data Pipelines, and Big Data Technologies.

- GitHub: [CHAYMAEHANINI](https://github.com/CHAYMAEHANINI)
- LinkedIn: [Chaymae Hanini](https://www.linkedin.com/in/chaymae-hanini/)

---

*This project is developed as a hands-on Data Engineering portfolio project, focusing on reliable ingestion, cloud storage, geospatial data quality, and scalable analytical architecture.*