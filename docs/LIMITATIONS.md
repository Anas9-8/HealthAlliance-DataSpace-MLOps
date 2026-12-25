# What this project cannot do

## The model

- It is weak. ROC-AUC is 0.63 (0.5 is guessing, 1 is perfect). Calling the 20 percent of patients with the highest score finds about one third of the later readmissions.
- A score is not a probability. The rare cases count more in training, so 0.6 does not mean 60 percent.
- The borders between low, medium and high (0.30 and 0.60) are chosen, not derived from a study.
- Only five simple numbers per patient are used. Diagnoses are counted, not read.
- Whether a phone call prevents a readmission was not studied here.

## The data

- The stays are from US hospitals, 1999 to 2008. Nothing can be transferred to a German hospital.
- The three clinics are invented, and so are all patients on the website.
- Only FHIR records of the type `Patient` are checked. Nothing is exchanged with a hospital system.

## The required steps

- They are a shortened example from the German framework agreement on discharge management. They do not replace the agreement or the rules of a hospital.

## Operation

- There is no permanent deployment. The Kubernetes files run in a test cluster that is deleted after a few minutes.
- The Airflow jobs were started by hand. There is no history of runs on a schedule.
- A new training started from the website runs inside the web service. That is fine for a demo. In daily use it belongs into the Airflow job.
- With several worker processes, each one only knows its own training status.
- Tables are created at the start. For a database with real data, a tool for schema changes would be needed first.
- Prometheus checks the alarm rules, but no message is sent to anybody.

## Security

- The accounts `admin` and `analyst` have simple passwords in the local demo. With `APP_ENV=production` the service refuses them.
- There is no HTTPS in the local setup, no lock after many wrong passwords and no limit on the number of requests.
- This is not a medical product. It must not be used for real patients.
