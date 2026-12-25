# Why it is built this way

**The model never decides about required steps.** `required_steps` does not even take the score as an input, and a test checks that. The model misses two of three readmissions when 20 percent of the patients get a call. Nobody may lose a medication plan because of that.

**Leaving something out needs a reason.** "Not needed" is only saved with a reason, an account and a time. Otherwise nobody can learn later why people disagreed with the model.

**No record, no answer.** If the database cannot save a score, the service answers with an error (503). A score that was used but not recorded is exactly what an audit trail must prevent.

**A model and its scaling belong together.** Both are saved in MLflow as one pipeline. Otherwise version 3 of the model could be used with the numbers of version 2, and nobody would notice.

**The registry first, a file as a fallback.** With `MODEL_URI` the service loads a version from MLflow. If MLflow does not answer, it uses the local file and says so in `GET /api/v1/model/info`.

**SQLite to try it, PostgreSQL to run it.** A fresh copy runs without any other program. Docker, Kubernetes and the tests on GitHub use PostgreSQL.

**No default secret.** Without `JWT_SECRET` the service does not start. A key that everybody can read in the source code would be worse than an error.

**Files in MinIO, the list in PostgreSQL.** The full record is a file. The database holds one line per record, so questions such as "how many arrived last week" need no search through files.

**The service gets no rights in Kubernetes.** It never talks to Kubernetes, so its account may do nothing there.

**A real test cluster instead of only checking the files.** `scripts/kind_smoke.sh` starts a small cluster, applies every file, waits until the service answers and deletes the cluster. The first run found three mistakes that a check of the files alone had not found: a missing namespace, a refused host name and too little memory.
