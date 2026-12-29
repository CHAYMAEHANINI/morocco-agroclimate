# Operations guide

## Repository variables

GitHub → Settings → Secrets and variables → Actions → Variables.

| Variable | Where the value comes from |
|---|---|
| `GCP_PROJECT_ID` | Your Google Cloud project ID |
| `GCS_BUCKET_NAME` | `terraform output -raw bucket_name` |
| `GCP_WIF_PROVIDER` | `terraform output -raw github_workload_identity_provider` |
| `GCP_SERVICE_ACCOUNT` | `terraform output -raw pipeline_service_account` |

Run the Terraform commands in `terraform/environments/dev`.

## Run the pipeline

**From GitHub:** Actions → Pipeline → Run workflow. Leave both dates empty to load everything that is missing. The end date is excluded.

**From a computer (fallback):** install the requirements and create the `.env` file first (see [How to run](../README.md#-how-to-run)).

```powershell
gcloud auth application-default login
python -m ingestion.src.run_pipeline
```

Run one of the two at a time.

**Large backfills:** load one month per run. A GitHub job stops after its time limit, and rows reach BigQuery only after all downloads of the run have succeeded.

## Deploy the dbt models

Merging into `main` runs CI, then CD. To redeploy by hand: Actions → CD → Run workflow.

To roll back, revert the commit on `main`: CD deploys the previous version of the models. A model that no longer exists in the code stays in BigQuery until you delete it.

## Troubleshooting

| Message | Cause | Action |
|---|---|---|
| `ConnectTimeoutError` to `data.chc.ucsb.edu` | The CHIRPS server cannot be reached from this machine | Run the job again later, or run from a computer |
| `Invalid value for "audience"` | `GCP_WIF_PROVIDER` is wrong | Copy the Terraform output, without quotes |
| `Invalid form of account ID` | `GCP_SERVICE_ACCOUNT` is not an email address | Copy the Terraform output |
| `assert_no_missing_days` fails | A period was skipped | Load the missing dates |

## Good to know

- Scheduled workflows of a public repository are disabled after 60 days without repository activity. Enable them again in the Actions tab.
- GitHub runners read the rasters from Cloud Storage over the internet, which adds a small egress cost.
