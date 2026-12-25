# Where the data comes from

## The public data set

"Diabetes 130-US Hospitals for Years 1999-2008" from the UCI Machine Learning Repository. After cleaning, 101,763 hospital stays remain. Five details of each stay are used: age, sex, number of diagnoses, number of medicines, and hospital stays in the year before.

DVC keeps the steps together. `make dvc-repro` runs only what has changed.

| Step | Script | Result |
|---|---|---|
| fetch | `scripts/prepare_data.py fetch` | the raw file, 16 MB, not in Git |
| prepare | `scripts/prepare_data.py process` | `data/processed/patients.csv`, 1.9 MB, in Git |
| train | `scripts/train.py` | the model, not in Git, and `metrics/train_metrics.json`, in Git |

The small table is in Git on purpose. So everybody can train and test right after cloning, without a download.

## Patient records in FHIR format

FHIR is the format in which hospital systems exchange records. The service checks records of the type `Patient` in three layers. Each error message says which layer found it.

1. **The standard itself:** field names, types and date formats, checked with the official R4B models of the package `fhir.resources`.
2. **Fixed word lists:** `gender` must be `male`, `female`, `other` or `unknown`.
3. **The rules of this project:** `id`, `gender` and `birthDate` must be there. FHIR does not require them, so these messages start with `profile:`.

A record that fits looks like this:

```json
{"resourceType": "Patient", "id": "test-001", "gender": "male", "birthDate": "1960-01-01"}
```

The Airflow job `fhir_data_ingestion` makes invented records, checks them, puts the file into MinIO and one line per record into PostgreSQL. No real clinic is connected.
