"""Data loading, FHIR validation and feature engineering."""

import numpy as np
import pandas as pd

FEATURE_COLUMNS = [
    "age",
    "num_conditions",
    "num_medications",
    "recent_encounters",
    "gender_encoded",
]
FHIR_REQUIRED_FIELDS = ["resourceType", "id", "gender", "birthDate"]


def load_patient_data(filepath: str) -> pd.DataFrame:
    """Read a patient CSV into a DataFrame."""
    return pd.read_csv(filepath)


def preprocess_features(df: pd.DataFrame) -> pd.DataFrame:
    """Encode gender and return only the known feature columns, missing values filled with zero."""
    df = df.copy()
    if "gender" in df.columns:
        df["gender_encoded"] = (df["gender"].str.lower() == "male").astype(int)
    return df[[c for c in FEATURE_COLUMNS if c in df.columns]].fillna(0)


def validate_fhir_record(record: dict) -> bool:
    """Return True when the record carries every field a minimal FHIR R4 Patient needs."""
    return all(field in record for field in FHIR_REQUIRED_FIELDS)


def generate_training_data(n_patients: int = 1000, seed: int = 42) -> pd.DataFrame:
    """Synthetic fallback used only when the processed patient CSV is unavailable.

    Thresholds mirror the real-data calibrated scoring in the API so the shape of the
    synthetic target resembles the observed data.
    """
    rng = np.random.default_rng(seed)
    age = rng.integers(18, 95, n_patients)
    conditions = rng.integers(1, 16, n_patients)
    medications = rng.integers(1, 40, n_patients)
    encounters = rng.integers(0, 10, n_patients)
    gender = rng.integers(0, 2, n_patients)

    risk = (
        (encounters > 1) * 0.35
        + (medications > 15) * 0.25
        + (age > 65) * 0.20
        + (conditions > 7) * 0.20
    )
    risk = np.clip(risk + rng.normal(0, 0.04, n_patients), 0, 1)

    return pd.DataFrame(
        {
            "age": age,
            "num_conditions": conditions,
            "num_medications": medications,
            "recent_encounters": encounters,
            "gender_encoded": gender,
            "readmitted": (risk > 0.40).astype(int),
        }
    )


def parse_institution_data(institution_id: str, records: list[dict]) -> pd.DataFrame:
    """Build a DataFrame of valid FHIR records for one institution, skipping invalid ones."""
    rows = [
        {
            "patient_id": r["id"],
            "institution": institution_id,
            "gender": r["gender"],
            "birth_date": r["birthDate"],
        }
        for r in records
        if validate_fhir_record(r)
    ]
    return pd.DataFrame(rows)
