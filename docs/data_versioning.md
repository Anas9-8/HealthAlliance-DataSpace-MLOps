# Data and model versioning with DVC

DVC drives the data preparation and training pipeline in this repository. Numbers and results
here trace to `docs/VERIFIED_FACTS.md`.

## The pipeline

`dvc.yaml` defines three stages.

| Stage | Command | Inputs | Outputs |
|---|---|---|---|
| `fetch` | `python scripts/prepare_data.py fetch` | `scripts/prepare_data.py` | `data/raw/diabetes_readmission.csv` |
| `prepare` | `python scripts/prepare_data.py process` | the script and the raw file | `data/processed/patients.csv` |
| `train` | `python scripts/train.py --data data/processed/patients.csv` | the script, `src/data`, `src/models`, the processed CSV | `models/readmission_model.pkl`, `metrics/train_metrics.json` |

Reproduce everything:

```bash
make dvc-repro
```

The Make target puts the project virtualenv on `PATH` so the `python` inside each stage command
is the project interpreter. Running `dvc repro` directly works too if the virtualenv is
activated.

Inspect what a run produced:

```bash
dvc metrics show
dvc status
dvc dag
```

## What is cached and what is not

Two of the outputs are declared with `cache: false`:

- `data/processed/patients.csv` stays in git. It is 1.8 MB, readable and diffable, and keeping
  it in git means a fresh clone can train and run the tests without pulling from a remote.
- `metrics/train_metrics.json` stays in git so metric changes show up in a diff.

The other two go to the DVC remote and are gitignored:

- `data/raw/diabetes_readmission.csv`, 16 MB
- `models/readmission_model.pkl`, 8 MB

`dvc pull` restores the cached pair. It will not restore the processed CSV, because git already
has it.

## Remotes

Two remotes are configured in `.dvc/config`.

```
localstore   .dvc-storage        (default)
minio        s3://healthalliance-dvc  endpointurl http://localhost:9000
```

`localstore` is a directory remote inside the working copy. It works with no services running
and it is machine local: it is gitignored, so cloning the repository elsewhere gives an empty
remote.

`minio` points at the S3-compatible service in `docker-compose.yml`. Its credentials live in
`.dvc/config.local`, which is untracked, so no key is committed.

### Switching remote

To the MinIO service that compose already runs:

```bash
docker compose up -d minio
dvc remote default minio
dvc remote modify --local minio access_key_id minioadmin
dvc remote modify --local minio secret_access_key minioadmin_change_in_production
dvc push
```

To real S3:

```bash
dvc remote add -d s3 s3://your-bucket/dvc
dvc remote modify s3 region eu-central-1
# credentials come from the usual AWS chain, or:
dvc remote modify --local s3 access_key_id "$AWS_ACCESS_KEY_ID"
dvc remote modify --local s3 secret_access_key "$AWS_SECRET_ACCESS_KEY"
dvc push
```

Put credentials in `.dvc/config.local` with `--local`, never in `.dvc/config`. The first is
gitignored. The second is committed.

## Starting from a clean checkout

```bash
git clone <repo> && cd HealthAlliance-DataSpace-MLOps
make setup
dvc pull      # restores the raw file and the model, if the remote is reachable
make dvc-repro
```

If the remote is not reachable, `dvc repro` rebuilds everything from the UCI source instead.
That needs network access for the `fetch` stage and takes about 20 seconds end to end.

## Known limits

- The default remote is local storage, so it is not shared. Point DVC at MinIO or S3 before
  collaborating.
- `fetch` downloads from the UCI archive. It is the only stage that needs the network.
- DVC is pinned to 3.67.1. Version 3.30.0, which the project declared before, no longer runs
  against current releases of `pathspec` and `dvc-objects`.
