# Scheduled execution of the pipeline on Cloud Run.

variable "pipeline_image" {
  description = "Container image. Leave empty until the first image is built."
  type        = string
  default     = ""
}

resource "google_project_service" "pipeline" {
  for_each = toset([
    "artifactregistry.googleapis.com",
    "cloudbuild.googleapis.com",
    "cloudscheduler.googleapis.com",
    "run.googleapis.com",
  ])

  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

resource "google_artifact_registry_repository" "pipeline" {
  project       = var.project_id
  location      = var.region
  repository_id = "agroclimate"
  format        = "DOCKER"

  depends_on = [google_project_service.pipeline]
}

resource "google_cloud_run_v2_job" "pipeline" {
  count = var.pipeline_image == "" ? 0 : 1

  project             = var.project_id
  location            = var.region
  name                = "agroclimate-pipeline"
  deletion_protection = false

  template {
    template {
      service_account = google_service_account.pipeline.email
      timeout         = "86400s"
      max_retries     = 1

      containers {
        image = var.pipeline_image

        resources {
          limits = {
            cpu    = "1"
            memory = "4Gi"
          }
        }

        dynamic "env" {
          for_each = {
            GCP_PROJECT_ID  = var.project_id
            GCS_BUCKET_NAME = var.bucket_name
            GCP_REGION      = var.region
            CHIRPS_VERSION  = "3.0"
            CHIRPS_PRODUCT  = "rnl"
            CHIRPS_BASE_URL = "https://data.chc.ucsb.edu/products/CHIRPS/v3.0/daily/final/rnl"
          }

          content {
            name  = env.key
            value = env.value
          }
        }
      }
    }
  }

  # The image is updated by the deployment workflow.
  lifecycle {
    ignore_changes = [template[0].template[0].containers[0].image]
  }

  depends_on = [google_project_service.pipeline]
}

resource "google_service_account" "scheduler" {
  project      = var.project_id
  account_id   = "agroclimate-scheduler"
  display_name = "AgroClimate Scheduler"
}

resource "google_cloud_run_v2_job_iam_member" "scheduler" {
  count = var.pipeline_image == "" ? 0 : 1

  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_job.pipeline[0].name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.scheduler.email}"
}

# CHIRPS publishes the previous month between about the 11th and the 26th.
resource "google_cloud_scheduler_job" "monthly" {
  count = var.pipeline_image == "" ? 0 : 1

  project   = var.project_id
  region    = var.region
  name      = "agroclimate-monthly"
  schedule  = "0 6 28 * *"
  time_zone = "Africa/Casablanca"

  # CHIRPS is unreachable from Cloud Run: GitHub Actions runs the schedule.
  paused = true

  http_target {
    http_method = "POST"
    uri         = "https://run.googleapis.com/v2/projects/${var.project_id}/locations/${var.region}/jobs/${google_cloud_run_v2_job.pipeline[0].name}:run"

    oauth_token {
      service_account_email = google_service_account.scheduler.email
    }
  }

  depends_on = [google_project_service.pipeline]
}
