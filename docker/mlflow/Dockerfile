# MLflow tracking server for the SFT monitor (docs/sft.md): runs in PostgreSQL (database `mlflow`),
# adapters and predictions in the `mlflow-artifacts` volume, served through the server.
FROM ghcr.io/mlflow/mlflow:v3.18.1@sha256:1e80413dc811c16a74a67d32092e144cd45b76bfb4fbabee23ea0d454b180607
RUN pip install --no-cache-dir psycopg2-binary==2.9.11
