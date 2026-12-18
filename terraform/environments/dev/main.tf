resource "google_project_service" "iam" {
  project            = var.project_id
  service            = "iam.googleapis.com"
  disable_on_destroy = false
}

resource "google_storage_bucket" "data_lake" {
  name                        = var.bucket_name
  project                     = var.project_id
  location                    = var.region
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false

  labels = {
    project     = "morocco-agroclimate"
    environment = var.environment
    managed_by  = "terraform"
  }
}

locals {
  dataset_ids = toset([
    "raw",
    "staging",
    "marts"
  ])
}

resource "google_bigquery_dataset" "datasets" {
  for_each = local.dataset_ids

  project                    = var.project_id
  dataset_id                 = each.value
  location                   = var.region
  delete_contents_on_destroy = false

  labels = {
    project     = "morocco-agroclimate"
    environment = var.environment
    managed_by  = "terraform"
  }
}

resource "google_service_account" "pipeline" {
  project      = var.project_id
  account_id   = "agroclimate-pipeline"
  display_name = "AgroClimate Data Pipeline"
  description  = "Identity used by the AgroClimate data pipeline"

  depends_on = [
    google_project_service.iam
  ]
}

resource "google_storage_bucket_iam_member" "pipeline_storage" {
  bucket = google_storage_bucket.data_lake.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.pipeline.email}"
}

resource "google_project_iam_member" "pipeline_bigquery_job" {
  project = var.project_id
  role    = "roles/bigquery.jobUser"
  member  = "serviceAccount:${google_service_account.pipeline.email}"
}

resource "google_bigquery_dataset_iam_member" "pipeline_datasets" {
  for_each = google_bigquery_dataset.datasets

  project    = var.project_id
  dataset_id = each.value.dataset_id
  role       = "roles/bigquery.dataEditor"
  member     = "serviceAccount:${google_service_account.pipeline.email}"
}
