import json
import logging
import os
from datetime import datetime, timezone
import requests
from dotenv import load_dotenv
from google.cloud import bigquery, secretmanager

# Loads variables from .env if the file exists (ignored in Cloud Run)
load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

# Environment variables
STRAVA_CLIENT_ID = os.environ["STRAVA_CLIENT_ID"]
STRAVA_CLIENT_SECRET = os.environ["STRAVA_CLIENT_SECRET"]
STRAVA_REFRESH_TOKEN = os.environ["STRAVA_REFRESH_TOKEN"]
GCP_PROJECT_ID = os.environ["GCP_PROJECT_ID"]
BQ_DATASET = os.environ.get("BQ_DATASET", "raw_strava")
BQ_TABLE = os.environ.get("BQ_TABLE", "activities")
# Secret Manager secret ID holding the refresh token (e.g. "strava-refresh-token").
# When set, rotated refresh tokens are written back automatically. Leave unset locally.
STRAVA_REFRESH_TOKEN_SECRET = os.environ.get("STRAVA_REFRESH_TOKEN_SECRET")


def get_strava_access_token() -> str:
    """Exchanges the long-lived refresh token for a fresh 6-hour access token."""
    logging.info("Refreshing Strava access token...")
    response = requests.post(
        "https://www.strava.com/oauth/token",
        data={
            "client_id": STRAVA_CLIENT_ID,
            "client_secret": STRAVA_CLIENT_SECRET,
            "refresh_token": STRAVA_REFRESH_TOKEN,
            "grant_type": "refresh_token",
        },
        timeout=15,
    )
    response.raise_for_status()
    payload = response.json()

    # Strava may rotate the refresh token. Once it does, the old one stops working,
    # so the new one must be persisted before the next scheduled run.
    new_refresh_token = payload.get("refresh_token")
    if new_refresh_token and new_refresh_token != STRAVA_REFRESH_TOKEN:
        save_rotated_refresh_token(new_refresh_token)

    return payload["access_token"]


def save_rotated_refresh_token(new_refresh_token: str) -> None:
    """Writes a rotated refresh token to Secret Manager as a new secret version."""
    if not STRAVA_REFRESH_TOKEN_SECRET:
        logging.warning(
            "Strava issued a new refresh token, but STRAVA_REFRESH_TOKEN_SECRET is not set. "
            "Update the token in your .env / secret store manually."
        )
        return

    logging.info("Strava rotated the refresh token. Saving new version to Secret Manager...")
    client = secretmanager.SecretManagerServiceClient()
    parent = client.secret_path(GCP_PROJECT_ID, STRAVA_REFRESH_TOKEN_SECRET)
    try:
        version = client.add_secret_version(
            request={
                "parent": parent,
                "payload": {"data": new_refresh_token.encode("utf-8")},
            }
        )
    except Exception:
        # Fail loudly: if this isn't saved, tomorrow's run will be locked out.
        logging.exception("Failed to save rotated refresh token to Secret Manager.")
        raise

    # Log the version name only, never the token itself
    logging.info(f"Saved rotated refresh token as {version.name}.")


def fetch_activities(access_token: str, per_page: int = 100, max_pages: int = 5) -> list[dict]:
    """Fetches paginated summary activities from the Strava API."""
    headers = {"Authorization": f"Bearer {access_token}"}
    all_activities = []

    for page in range(1, max_pages + 1):
        logging.info(f"Fetching activities page {page}...")
        response = requests.get(
            "https://www.strava.com/api/v3/athlete/activities",
            headers=headers,
            params={"page": page, "per_page": per_page},
            timeout=15,
        )
        response.raise_for_status()
        batch = response.json()

        if not batch:
            break

        all_activities.extend(batch)
        if len(batch) < per_page:
            break

    logging.info(f"Fetched {len(all_activities)} total activities.")
    return all_activities


def load_to_bigquery(activities: list[dict]) -> None:
    """Loads raw activities into a staging table and merges them idempotently."""
    if not activities:
        logging.info("No activities to load. Exiting.")
        return

    client = bigquery.Client(project=GCP_PROJECT_ID)
    dataset_ref = f"{GCP_PROJECT_ID}.{BQ_DATASET}"
    target_table = f"{dataset_ref}.{BQ_TABLE}"
    staging_table = f"{dataset_ref}.{BQ_TABLE}_staging"

    # 1. Ensure dataset and target table exist
    client.create_dataset(dataset_ref, exists_ok=True)
    schema = [
        bigquery.SchemaField("activity_id", "INT64", mode="REQUIRED"),
        bigquery.SchemaField("ingested_at", "TIMESTAMP", mode="REQUIRED"),
        bigquery.SchemaField("raw_payload", "STRING", mode="REQUIRED"),
    ]
    client.create_table(bigquery.Table(target_table, schema=schema), exists_ok=True)

    # 2. Prepare rows (store full JSON string to prevent API schema drift errors)
    ingested_at = datetime.now(timezone.utc).isoformat()
    rows = [
        {
            "activity_id": act["id"],
            "ingested_at": ingested_at,
            "raw_payload": json.dumps(act),
        }
        for act in activities
    ]

    # 3. Overwrite staging table with the latest batch
    job_config = bigquery.LoadJobConfig(
        schema=schema,
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
    )
    load_job = client.load_table_from_json(rows, staging_table, job_config=job_config)
    load_job.result()
    logging.info(f"Loaded {len(rows)} rows into {staging_table}.")

    # 4. Merge staging into target table (updates existing IDs, inserts new ones)
    merge_query = f"""
        MERGE `{target_table}` T
        USING `{staging_table}` S
        ON T.activity_id = S.activity_id
        WHEN MATCHED THEN
            UPDATE SET
                T.ingested_at = S.ingested_at,
                T.raw_payload = S.raw_payload
        WHEN NOT MATCHED THEN
            INSERT (activity_id, ingested_at, raw_payload)
            VALUES (S.activity_id, S.ingested_at, S.raw_payload)
    """
    client.query(merge_query).result()
    logging.info(f"Successfully merged activities into {target_table}.")


if __name__ == "__main__":
    token = get_strava_access_token()
    data = fetch_activities(token)
    load_to_bigquery(data)