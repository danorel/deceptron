-- Runs once, on first start of an empty data volume.
-- deceptron: pipeline data; deceptron_test: pytest; prefect: Prefect server state;
-- mlflow: SFT training runs (docs/sft.md).
CREATE DATABASE deceptron_test;
CREATE DATABASE prefect;
CREATE DATABASE mlflow;
