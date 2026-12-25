"""Measure honestly what the call order is worth, on stays the model never saw in training.

python scripts/measure_followup.py
"""

import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sklearn.model_selection import train_test_split  # noqa: E402

from scripts.train import load_csv  # noqa: E402
from src.followup import found_by_calls  # noqa: E402
from src.models import FEATURES, RANDOM_STATE, TEST_SIZE, train_model  # noqa: E402


def main(data="data/processed/patients.csv", output="metrics/followup.json"):
    df = load_csv(data)
    model, scaler, metrics = train_model(df)
    # the same split as in train_model, so the test rows are really unseen
    _, X_test, _, y_test = train_test_split(
        df[FEATURES],
        df["readmitted"],
        test_size=TEST_SIZE,
        random_state=RANDOM_STATE,
        stratify=df["readmitted"],
    )
    scores = model.predict_proba(scaler.transform(X_test))[:, 1]
    result = {
        "roc_auc": metrics["roc_auc"],
        "n_test": len(y_test),
        "readmitted": int(y_test.sum()),
        "found_by_calls": {
            f"{share:.2f}": round(found_by_calls(y_test, scores, share), 4)
            for share in (0.05, 0.10, 0.20, 0.30, 0.50)
        },
    }
    with open(output, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
        f.write("\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
