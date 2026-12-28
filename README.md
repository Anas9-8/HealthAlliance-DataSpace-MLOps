<a href="https://anas9-8.github.io/healthalliance/"><img src="docs/bild.jpg" width="100%" alt="A patient room in the evening: files, a list on the screen, a telephone and a view of the city"></a>

<h1 align="center">HealthAlliance: who needs a call after leaving hospital?</h1>

<p align="center">Fixed rules say what every patient needs. A model only suggests <b>the order of extra calls</b>. People decide.</p>

<p align="center"><a href="https://anas9-8.github.io/healthalliance/"><img src="docs/demo.svg" height="48" alt="Try it live in the browser"></a></p>

> [!IMPORTANT]
> **This is a working program, not only a 3D animation.**
> **[▶ Try it yourself](https://anas9-8.github.io/healthalliance/#liste)** – decide who gets a call, change the data and see what changes. All people in it are invented. No sign-up.
> The 3D room above the tool explains how the process works.

<p align="center"><code>Python</code> <code>scikit-learn</code> <code>MLflow</code> <code>DVC</code> <code>Airflow</code> <code>FastAPI</code> <code>PostgreSQL</code> <code>Docker</code> <code>Kubernetes</code> <code>GitHub Actions</code></p>

> [!TIP]
> **This model is weak, and the project says so.** ROC-AUC 0.63, where 0.5 is guessing. The interesting question is what a weak model may still do, and what it must never do. In the demo, try to make it remove a required step.

> [!IMPORTANT]
> All patients shown are invented. The model must not be used for real patients. The service is not deployed anywhere, it is not a medical product and nobody has audited its data protection.

<table><tr><td width="33%" valign="top"><b>The problem</b><br><br>After discharge people should be well cared for, but a team cannot call everyone. In the public dataset used here, around one in nine hospital stays ends with a return within 30 days.</td><td width="33%" valign="top"><b>Rules first</b><br><br>Required steps such as a medication plan come from the German framework agreement on discharge management, with paragraph. The model cannot change them.</td><td width="33%" valign="top"><b>Then the model</b><br><br>100 decision trees vote on the order of extra calls. Staff may decide otherwise and write down why. Every decision is stored.</td></tr></table>

## How it works

![BPMN plan of the project](docs/prozess.svg)

Training and daily work are two separate paths. They meet only in one place: the stored model version. The plan is a real BPMN 2.0 file: [docs/prozess.bpmn](docs/prozess.bpmn). It opens, for example, at [bpmn.io](https://demo.bpmn.io/).

## Does the order help?

Measured on 20,353 hospital stays the model had never seen, 2,271 of them followed by a return within 30 days (`python scripts/measure_followup.py`):

| The team can call | Returns found with the order | At random |
|---|---|---|
| 5 % | 12 % | 5 % |
| 10 % | 20 % | 10 % |
| 20 % | 34 % | 20 % |
| 30 % | 47 % | 30 % |

Better than chance, but two of three are still missed at 20 %. Whether a call prevents a return was not studied here.

## Files and folders

```text
src/followup.py               required steps and order of calls
src/api/                      web service (FastAPI)
src/models/, src/pipelines/   training and model versions
src/db/                       stores every answer and decision (PostgreSQL)
scripts/                      prepare data, train, measure
dvc.yaml                      the steps from dataset to model, can be repeated exactly
airflow/dags/                 starts them every day and every week
frontend/                     website (React)
docker-compose.yml            starts everything on one computer
k8s/, deploy/kind/            the same for Kubernetes, tested in a small cluster
monitoring/                   Prometheus and Grafana
docs/                         architecture, API, decisions, limitations
tests/                        run with PostgreSQL on every push
```

## Run it

<details>
<summary><b>Only the web service</b></summary>

```bash
make setup      # installs, creates .env with a random secret
make test
make run        # then open http://localhost:8000/docs
```

The service trains the model at the first start and needs nothing else.

</details>

<details>
<summary><b>Everything together with Docker</b></summary>

```bash
make up
```

This starts the web service, website, PostgreSQL, MLflow, Airflow, MinIO, Prometheus and Grafana. The addresses are in [docs/run.md](docs/run.md).

</details>

<details>
<summary><b>What is tested</b></summary>

- The Python tests run on every push, with PostgreSQL.
- The same list of cases checks the Python code and the version in the browser (`tests/followup_cases.json`).
- The Kubernetes files are checked and applied to a small test cluster that is deleted afterwards. There is no permanent deployment.
- The Airflow jobs are checked in their own Docker image.

</details>

More detail: [architecture](docs/architecture.md), [API](docs/api_documentation.md), [design decisions](docs/DESIGN_DECISIONS.md), [data and FHIR records](docs/data.md).

## Limits

- The data comes from US hospitals, 1999 to 2008. It cannot be transferred to a German hospital.
- Five simple details per patient are not enough for a good prediction. The scores are not calibrated: 0.6 does not mean 60 percent.
- The list of required steps is a shortened example and does not replace the agreement or the rules of a hospital.
- No connection to a hospital information system. Records in FHIR format can be checked, only the resource Patient.

The full list is in [docs/LIMITATIONS.md](docs/LIMITATIONS.md). License: [MIT](LICENSE). Dataset: Diabetes 130-US Hospitals, UCI Machine Learning Repository.

Built with the help of AI tools. Simple explanation in German, with interview questions: [ERKLAERUNG.md](ERKLAERUNG.md).
