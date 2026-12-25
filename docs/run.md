# Run it on your computer

You need Python 3.10 or 3.11. For everything together you also need Docker.

## Only the service

```
make setup      # installs the packages and writes .env with a random secret
make test
make run        # http://localhost:8000/docs
```

## Everything with Docker

```
make up
```

| Service | Address |
|---|---|
| Website | http://localhost:5173 (sign in with `admin` / `admin123`, only for local use) |
| API | http://localhost:8000/docs |
| MLflow | http://localhost:5050 |
| Grafana | http://localhost:3001 |
| Prometheus | http://localhost:9091 |
| Airflow | http://localhost:8085 |
| MinIO | http://localhost:9001 |

`make down` stops everything. The data stays in Docker volumes.

## Ask the service

```
curl -X POST http://localhost:8000/api/v1/predict \
  -H "Content-Type: application/json" -H "X-API-Key: dev-key-klinik_a" \
  -d '{"patient_id":"P1","age":75,"gender":"male","conditions":["diabetes"],
       "medications":["metformin"],"recent_encounters":3,"institution_id":"klinik_a"}'
```

## If something does not work

- **403:** the header `X-API-Key` is missing or not in `API_KEYS` in `.env`.
- **The service stops at the start:** `JWT_SECRET` is missing in `.env`. `make setup` writes it.
- **Port already in use:** stop the other program or change the port in `docker-compose.yml`.
- **MLflow shows no runs:** train with `MLFLOW_TRACKING_URI=http://localhost:5050 make train`.
