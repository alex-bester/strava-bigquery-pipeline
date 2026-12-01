# Project Context: Strava to BigQuery ELT Pipeline

## Overview & Goal
A personal end-to-end cloud data engineering pipeline built to extract workout data from the Strava REST API, containerize the ingestion job with Docker, load raw data into Google BigQuery, and model analytical layers for reporting.

## Current Infrastructure & Naming
- **GitHub Repository:** `https://github.com` (branch: `main`)
- **Local Directory:** `~/test/strava-pipeline` (macOS 12, Python 3.12)
- **GCP Project ID:** `strava-pipeline-alex-2026` (Project Number: `1047664856039`)
- **GCP Region:** `europe-west1`
- **Service Account:** `strava-pipeline-sa@strava-pipeline-alex-2026.iam.gserviceaccount.com`
  - **IAM Roles:** `roles/bigquery.dataEditor`, `roles/bigquery.jobUser`, `roles/secretmanager.secretAccessor`, `roles/run.invoker`

## Pipeline Architecture (Completed)
1. **Extraction & Loading (`main.py`):**
   - Refreshes Strava OAuth2 access token using `STRAVA_CLIENT_ID`, `STRAVA_CLIENT_SECRET`, and `STRAVA_REFRESH_TOKEN`.
   - Paginates through `GET https://strava.com` (`per_page=100`, `max_pages=5`).
   - Lands raw JSON payloads into `strava-pipeline-alex-2026.raw_strava.activities_staging` (`WRITE_TRUNCATE`).
   - Executes an idempotent SQL `MERGE` on `activity_id` into the Bronze master table `strava-pipeline-alex-2026.raw_strava.activities`.
2. **Transformation (BigQuery):**
   - **Bronze:** `raw_strava.activities` (`activity_id`, `ingested_at`, `raw_payload`).
   - **Silver:** `raw_strava.activities_clean` (SQL view unpacking `activity_name`, `sport_type`, `distance_km`, `moving_minutes`, `elevation_gain_m`, `avg_heartrate`, `avg_watts`, and `start_time_sast`).
3. **Deployment & Orchestration:**
   - **Container:** Packaged via `Dockerfile` (`python:3.11-slim`) and stored in Artifact Registry (`cloud-run-source-deploy/strava-pipeline`).
   - **Secrets:** Stored in Google Secret Manager (`strava-client-secret`, `strava-refresh-token`).
   - **Compute:** Deployed as Cloud Run Job `strava-pipeline`.
   - **Schedule:** Triggered daily at `06:00 Africa/Johannesburg` (`0 6 * * *`) via Cloud Scheduler job `daily-strava-sync`.

## Security Conventions
- Local secrets live in `.env` (gitignored and dockerignored). Never hardcode credentials in `main.py` or commit them to Git.

## Planned Next Steps
1. **Gold-Layer Modeling:** Create aggregated BigQuery views/tables (e.g., `weekly_training_summary`) on top of `activities_clean` and connect to Looker Studio.
2. **Incremental Ingestion:** Update `fetch_activities()` in `main.py` to use Strava's `after` timestamp parameter so daily runs only fetch recent workouts instead of 500 historical activities.
3. **Automated Token Rotation:** Update `main.py` to writegit add back to Google Secret Manager if Strava issues a rotated `refresh_token`.
4. **Public Documentation:** Add a clean `README.md` to the GitHub repository.
