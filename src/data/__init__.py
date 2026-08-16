"""Data loading, FHIR validation and feature engineering."""

import re
from datetime import date, datetime, timezone
from typing import Any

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

# FHIR R4 Patient constraints that this project enforces. This is a deliberate subset of the
# specification, listed here so the checks are not a matter of reading the code:
#   - resourceType must be exactly "Patient"
#   - id must match the FHIR id type [A-Za-z0-9-.]{1,64}
#   - gender must be one of the AdministrativeGender value set
#   - birthDate must be a FHIR date (YYYY, YYYY-MM or YYYY-MM-DD), a real calendar date, and
#     not in the future
# Anything else in the resource, including extensions and contained resources, is not checked.
FHIR_RESOURCE_TYPE = "Patient"
FHIR_ID_PATTERN = re.compile(r"^[A-Za-z0-9\-.]{1,64}$")
FHIR_GENDERS = ("male", "female", "other", "unknown")
FHIR_DATE_FORMATS = (("%Y-%m-%d", 10), ("%Y-%m", 7), ("%Y", 4))
EARLIEST_PLAUSIBLE_BIRTH_YEAR = 1870


def load_patient_data(filepath: str) -> pd.DataFrame:
    """Read a patient CSV into a DataFrame."""
    return pd.read_csv(filepath)


def preprocess_features(df: pd.DataFrame) -> pd.DataFrame:
    """Encode gender and return only the known feature columns, missing values filled with zero."""
    df = df.copy()
    if "gender" in df.columns:
        df["gender_encoded"] = (df["gender"].str.lower() == "male").astype(int)
    return df[[c for c in FEATURE_COLUMNS if c in df.columns]].fillna(0)


def _parse_fhir_date(value: str) -> date | None:
    """Parse a FHIR ``date`` (YYYY, YYYY-MM or YYYY-MM-DD). Returns None when malformed."""
    for fmt, length in FHIR_DATE_FORMATS:
        if len(value) == length:
            try:
                return datetime.strptime(value, fmt).date()
            except ValueError:
                return None
    return None


def validate_fhir_patient(record: Any) -> list[str]:
    """Validate one FHIR R4 Patient resource and return a list of problems.

    An empty list means the record is accepted. See ``FHIR_*`` above for exactly what is and is
    not checked.
    """
    if not isinstance(record, dict):
        return ["record must be a JSON object"]

    errors: list[str] = []

    for field in FHIR_REQUIRED_FIELDS:
        if field not in record or record[field] is None:
            errors.append(f"missing required field '{field}'")

    resource_type = record.get("resourceType")
    if resource_type is not None and resource_type != FHIR_RESOURCE_TYPE:
        errors.append(f"resourceType must be '{FHIR_RESOURCE_TYPE}', got '{resource_type}'")

    identifier = record.get("id")
    if identifier is not None:
        if not isinstance(identifier, str) or not FHIR_ID_PATTERN.match(identifier):
            errors.append("id must match the FHIR id type [A-Za-z0-9-.]{1,64}")

    gender = record.get("gender")
    if gender is not None:
        if not isinstance(gender, str) or gender.lower() not in FHIR_GENDERS:
            errors.append(f"gender must be one of {', '.join(FHIR_GENDERS)}, got '{gender}'")

    birth_date = record.get("birthDate")
    if birth_date is not None:
        if not isinstance(birth_date, str):
            errors.append("birthDate must be a string")
        else:
            parsed = _parse_fhir_date(birth_date)
            if parsed is None:
                errors.append(f"birthDate '{birth_date}' is not a valid FHIR date")
            elif parsed > datetime.now(timezone.utc).date():
                errors.append(f"birthDate '{birth_date}' is in the future")
            elif parsed.year < EARLIEST_PLAUSIBLE_BIRTH_YEAR:
                errors.append(f"birthDate '{birth_date}' is implausibly early")

    return errors


def validate_fhir_record(record: Any) -> bool:
    """Return True when the record is an acceptable FHIR R4 Patient resource."""
    return not validate_fhir_patient(record)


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
