<div align='center'>

# 🌦️ Morocco AgroClimate Intelligence Platform

![Python](https://img.shields.io/badge/Python-3.12-blue?logo=python&logoColor=white)
![Google Cloud](https://img.shields.io/badge/Google%20Cloud-GCP-4285F4?logo=googlecloud&logoColor=white)
![Terraform](https://img.shields.io/badge/IaC-Terraform-844FBA?logo=terraform&logoColor=white)
![Cloud Storage](https://img.shields.io/badge/Cloud_Storage-4285F4?style=flat-square&logo=googlecloudstorage&logoColor=white)
![dbt](https://img.shields.io/badge/Transformation-dbt-FF694B?logo=dbt&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-2088FF?style=flat-square&logo=githubactions&logoColor=white)
![Power BI](https://img.shields.io/badge/Dashboard-Power%20BI-F2C811?logo=powerbi&logoColor=black)

An end-to-end data engineering project that turns daily satellite-based rainfall rasters into a tested star schema and a Power BI dashboard, for Morocco and its 12 regions.

[![CI](https://github.com/CHAYMAEHANINI/morocco-agroclimate/actions/workflows/ci.yml/badge.svg)](https://github.com/CHAYMAEHANINI/morocco-agroclimate/actions/workflows/ci.yml)
[![CD](https://github.com/CHAYMAEHANINI/morocco-agroclimate/actions/workflows/cd.yml/badge.svg)](https://github.com/CHAYMAEHANINI/morocco-agroclimate/actions/workflows/cd.yml)
[![Pipeline](https://github.com/CHAYMAEHANINI/morocco-agroclimate/actions/workflows/pipeline.yml/badge.svg)](https://github.com/CHAYMAEHANINI/morocco-agroclimate/actions/workflows/pipeline.yml)



</div>

**Contents:** [Results](#-key-results-20242025) · [Architecture](#️-architecture) · [Automation](#️-automation-and-cicd) · [Dashboard](#-dashboard) · [Data quality](#-data-quality) · [How to run](#-how-to-run) · [Operations guide](docs/operations.md)

---

## 📈 Key results (2024–2025)

| Year | Rainfall (mm) | Rainy days | Highest value, one pixel and one day (mm) |
|---|---|---|---|
| 2024 | 185.6 | 46 | 166.6 |
| 2025 | 221.2 (+19.2%) | 64 | 115.0 |

- **10 of 12 regions** received more rain in 2025. Laâyoune-Sakia El Hamra (-49.8%) and Guelmim-Oued Noun (-39.2%) received less.
- **Strong north–south gap in 2025:** 853.1 mm in Tangier-Tetouan-Al Hoceima against 27.6 mm in Laâyoune-Sakia El Hamra.
- **Largest increase:** Rabat-Salé-Kenitra (+48.5%).
- **December 2025** was the wettest month of the two years at national level.

> Two years are not enough to describe a climate trend.

---

## 🏗️ Architecture

![Technical architecture](docs/architecture/architecture.png)

| Layer | Technology | Content |
|---|---|---|
| Bronze | Google Cloud Storage | One original GeoTIFF per day, partitioned by date |
| Raw | BigQuery `raw` | `chirps_daily_morocco`, `chirps_daily_regions` |
| Silver | BigQuery `staging` | `stg_chirps_daily`, `stg_chirps_regions` |
| Gold | BigQuery `marts` | Star schema and aggregated marts |
| Infrastructure | Terraform | Bucket, datasets, service account, IAM and Workload Identity Federation |
| CI/CD and scheduling | GitHub Actions | Checks, dbt deployment, monthly pipeline |

dbt cannot read rasters, so the step from pixels to numbers is done in Python.

### Star schema

```mermaid
erDiagram
    dim_date ||--o{ fct_rainfall_daily : date_day
    dim_region ||--o{ fct_rainfall_daily : region_code
    fct_rainfall_daily {
        date date_day
        string region_code
        float mean_mm
        float max_mm
        int valid_pixels
        int rainy_pixels
        float rain_pixel_sum_mm
    }
    dim_date {
        date date_day
        int year
        int quarter
        int month
        string month_name
        date month_start
    }
    dim_region {
        string region_code
        string region_name
    }
```

The grain of the fact table is one day and one region. National values are computed from the regions, weighted by their pixel counts, and a dbt test checks that they match the national statistics.

---

## ⚙️ Automation and CI/CD

| Workflow | Trigger | What it does |
|---|---|---|
| [CI](.github/workflows/ci.yml) | Pull request, push to `main` | Ruff, unit tests, `dbt parse`, Terraform format and validate |
| [CD](.github/workflows/cd.yml) | CI success on `main`, or manual | `dbt build`: deploys and tests the models in BigQuery |
| [Pipeline](.github/workflows/pipeline.yml) | Days 27 to 29 at 06:00 and 18:00 UTC, or manual | Loads the dates not yet in BigQuery, then runs `dbt build` |

GitHub Actions signs in to Google Cloud with Workload Identity Federation: no service account key is stored. Only the `main` branch of this repository is accepted.

Infrastructure changes are applied by hand with `terraform apply`, after reviewing the plan.

**Design decision.** The pipeline first ran as a Cloud Run job. Connections from Cloud Run to the CHIRPS server timed out, so it moved to GitHub Actions. Some hosted runners also time out, hence several scheduled attempts. A local run is the fallback.

---

## 📊 Dashboard

File: [`powerbi/morocco-agroclimate-dashboard.pbix`](powerbi/morocco-agroclimate-dashboard.pbix)

### National View
![National View](docs/dashboard/01_Vue_national_dashboard.png)

### Regional analysis
![Regional analysis](docs/dashboard/02_Regions_dashboard.png)

### Seasonality
![Seasonality](docs/dashboard/03_Seasons_dashboard.png)

---

## ✅ Data quality

- **Ingestion:** raster format, CRS and full pixel read, SHA-256 checksum, create-only upload, size and checksum verification.
- **Audit:** missing, infinite and negative values, and pixel-count reconciliation inside Morocco.
- **dbt tests:** unique keys, relationships, no missing day, 12 regions every day, regional values matching the national ones.
- **Unit tests:** run offline, without a Google Cloud account.

---

## 🚀 How to run

**Prerequisites:** Python 3.12, Terraform, Google Cloud SDK and a Google Cloud project with billing enabled.

### 1. Setup

```powershell
git clone https://github.com/CHAYMAEHANINI/morocco-agroclimate.git
cd morocco-agroclimate
python -m pip install -r requirements.txt -r requirements-dbt.txt
gcloud auth application-default login
```

Create a `.env` file from `.env.example`. Never commit it.

### 2. Infrastructure

```powershell
cd terraform/environments/dev
terraform init
terraform apply -var="project_id=YOUR_PROJECT" -var="bucket_name=YOUR_BUCKET"
cd ../../..
```

For another project, also set `GCP_PROJECT_ID` as an environment variable before running dbt. For a fork, add `-var="github_repository=OWNER/REPO"` so that its workflows can sign in.

### 3. Pipeline

End dates are exclusive. Each full run transfers about 10 GB.

```powershell
python -m ingestion.src.chirps_to_bronze --start-date 2024-01-01 --end-date 2026-01-01
python -m ingestion.src.chirps_to_bigquery --start-date 2024-01-01 --end-date 2026-01-01
python -m ingestion.src.chirps_regions_to_bigquery --start-date 2024-01-01 --end-date 2026-01-01
cd dbt
dbt build --profiles-dir .
cd ..
```

Optional quality report:

```powershell
python -m ingestion.src.chirps_quality_audit --start-date 2024-01-01 --end-date 2024-01-04
```

### 4. Tests

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest
```

### 5. GitHub Actions

Add four repository variables: `GCP_PROJECT_ID`, `GCS_BUCKET_NAME`, `GCP_WIF_PROVIDER` and `GCP_SERVICE_ACCOUNT`. The [operations guide](docs/operations.md) explains where each value comes from.

---

## ⚠️ Limitations

- Rainfall is the simple mean of 0.05° pixels, not weighted by pixel area.
- A rainy day is a day whose mean reaches 1 mm over the selected area.
- CHIRPS is a satellite and station estimate, not a ground measurement at a given place.
- The CHIRPS server is not always reachable from cloud runners, so a scheduled run can fail.
- A year that is not complete must not be compared with a full year.

## 🗺️ Next steps

- [ ] Compare years over the same period in the annual marts.
- [ ] Add more years to study trends.
- [ ] Store the Terraform state in Cloud Storage and run `terraform plan` in CI.

---

## 🌍 Sources

- [CHIRPS v3.0, Climate Hazards Center](https://www.chc.ucsb.edu/data/chirps3)
- [geoBoundaries](https://www.geoboundaries.org/), gbOpen MAR ADM0 and ADM1

## 👩‍💻 Author

**Chaymae Hanini**, Master's student in Big Data & Smart Systems

[GitHub](https://github.com/CHAYMAEHANINI) · [LinkedIn](https://www.linkedin.com/in/chaymae-hanini/)
