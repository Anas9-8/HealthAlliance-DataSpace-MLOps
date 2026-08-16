"""Fetch the UCI Diabetes 130-US Hospitals dataset and reduce it to the training format.

Two steps, so that DVC can reproduce them separately:

    python scripts/prepare_data.py fetch     # download the raw file
    python scripts/prepare_data.py process   # raw file to data/processed/patients.csv
    python scripts/prepare_data.py all       # both (default)

Source: https://archive.ics.uci.edu/dataset/296/diabetes+130-us+hospitals+for+years+1999-2008
101,766 diabetic patient encounters from 130 US hospitals (1999-2008).
Target: readmitted within 30 days (binary).
"""

import argparse
import logging
import os

import numpy as np
import pandas as pd

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("prepare_data")

RAW_PATH = os.getenv("RAW_DATA_PATH", "data/raw/diabetes_readmission.csv")
PROCESSED_PATH = os.getenv("TRAINING_DATA_PATH", "data/processed/patients.csv")
NUMERIC_COLUMNS = ["age", "num_conditions", "num_medications", "recent_encounters", "readmitted"]
UCI_DATASET_ID = 296


def fetch(raw_path: str = RAW_PATH) -> str:
    """Download the raw UCI dataset to ``raw_path``. Requires network access."""
    from ucimlrepo import fetch_ucirepo

    logger.info("Downloading UCI dataset %d", UCI_DATASET_ID)
    dataset = fetch_ucirepo(id=UCI_DATASET_ID)
    raw = dataset.data.features.copy()
    raw["readmitted"] = dataset.data.targets["readmitted"].values
    os.makedirs(os.path.dirname(raw_path) or ".", exist_ok=True)
    raw.to_csv(raw_path, index=False)
    logger.info("Saved %d rows to %s", len(raw), raw_path)
    return raw_path


def _age_midpoint(value) -> float:
    """Convert a UCI age range such as "[70-80)" to its midpoint."""
    text = str(value).strip()
    if text.startswith("["):
        low = int(text[1 : text.index("-")])
        high = int(text[text.index("-") + 1 : text.index(")")])
        return (low + high) // 2
    return np.nan


def process(raw: pd.DataFrame, processed_path: str = PROCESSED_PATH) -> pd.DataFrame:
    """Reduce the raw dataset to the six columns the model trains on."""
    df = raw.copy()
    df["age_int"] = df["age"].apply(_age_midpoint)
    df = df[df["gender"].isin(["Male", "Female"])].copy()

    # Column order matches the committed data/processed/patients.csv so that a rerun of this
    # step reproduces that file byte for byte.
    processed = pd.DataFrame(
        {
            "age": df["age_int"],
            "gender": df["gender"].str.lower(),
            "num_conditions": df["number_diagnoses"],
            "num_medications": df["num_medications"],
            "recent_encounters": df["number_inpatient"],
            "readmitted": df["readmitted"].map({"<30": 1, ">30": 0, "NO": 0}),
        }
    ).dropna()
    # Cast only the numeric columns; gender stays as readable text.
    processed[NUMERIC_COLUMNS] = processed[NUMERIC_COLUMNS].astype(int)

    os.makedirs(os.path.dirname(processed_path) or ".", exist_ok=True)
    processed.to_csv(processed_path, index=False)

    logger.info("Wrote %d patients to %s", len(processed), processed_path)
    logger.info(
        "Readmitted within 30 days: %d (%.1f%%)",
        processed["readmitted"].sum(),
        processed["readmitted"].mean() * 100,
    )
    return processed


def load_raw(raw_path: str = RAW_PATH) -> pd.DataFrame:
    """Read the raw file, downloading it first if it is not there."""
    if not os.path.exists(raw_path):
        fetch(raw_path)
    return pd.read_csv(raw_path, low_memory=False)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", nargs="?", default="all", choices=["fetch", "process", "all"])
    parser.add_argument("--raw", default=RAW_PATH)
    parser.add_argument("--processed", default=PROCESSED_PATH)
    args = parser.parse_args()

    if args.step in ("fetch", "all"):
        if os.path.exists(args.raw) and args.step == "all":
            logger.info("Raw file already present at %s", args.raw)
        else:
            fetch(args.raw)

    if args.step in ("process", "all"):
        process(pd.read_csv(args.raw, low_memory=False), args.processed)


if __name__ == "__main__":
    main()
