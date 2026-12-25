# The web service (API)

`make run` starts it. The full description with every field is made from the code and always up to date: http://localhost:8000/docs

| Address | What it does | Who |
|---|---|---|
| `POST /api/v1/followup` | list for tomorrow's discharges: required steps and order of the calls | key or sign-in |
| `POST /api/v1/followup/decisions` | saves what a person decided | key or sign-in |
| `GET /api/v1/followup/decisions?patient_id=A-2` | all decisions about one patient | key or sign-in |
| `POST /api/v1/predict` | score of one patient, saved in the audit trail | key or sign-in |
| `GET /api/v1/predictions` | the audit trail | sign-in |
| `POST /api/v1/data/ingest` | checks patient records in FHIR format and lists the good ones | key or sign-in |
| `GET /api/v1/data/ingested` | which records arrived | sign-in |
| `GET /api/v1/institutions` | the three invented clinics and how many scores each one asked for | key or sign-in |
| `GET /api/v1/model/info`, `GET /api/v1/services` | which model runs, which parts can be reached | sign-in |
| `/api/v1/admin/users`, `/api/v1/admin/retrain` | accounts, new training | admin |
| `POST /api/v1/auth/login` | sign-in, gives a token | everybody |
| `GET /health`, `GET /health/ready` | does the service run, does the database answer | everybody |

A key goes into the header `X-API-Key`, a token into `Authorization: Bearer`.

## Example: the follow-up list

```bash
curl -X POST http://localhost:8000/api/v1/followup \
  -H "Content-Type: application/json" -H "X-API-Key: dev-key-klinik_a" \
  -d '{"capacity": 1, "patients": [{"patient_id": "A-2", "age": 78, "gender": "female",
       "num_conditions": 9, "num_medications": 22, "recent_encounters": 6,
       "discharge_medications": 5, "complex_need": true, "home_care": false}]}'
```

`capacity` is the number of calls the team can make. The answer lists the patients in the order of the score. `steps` holds the required steps with their paragraph, `call` says whether a call still fits. The score never changes the steps.

## Example: a decision

```json
{"patient_id": "A-2", "step": "call", "decision": "not_needed", "reason": "Daughter lives there"}
```

`decision` is `done` or `not_needed`. Without a reason, `not_needed` is refused (422).

## Errors

| Code | Meaning |
|---|---|
| 401 | the token is missing or too old |
| 403 | the key is missing or wrong, or only an admin may do this |
| 422 | a field is missing or has a wrong value |
| 503 | the database does not answer. Nothing is served without being recorded |
