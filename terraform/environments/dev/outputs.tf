output "project_id" {
  value = var.project_id
}

output "bucket_name" {
  value = google_storage_bucket.data_lake.name
}

output "bucket_url" {
  value = "gs://${google_storage_bucket.data_lake.name}"
}

output "bigquery_datasets" {
  value = [
    for dataset in google_bigquery_dataset.datasets : dataset.dataset_id
  ]
}

output "pipeline_service_account" {
  value = google_service_account.pipeline.email
}
