"""Data loading, FHIR validation and feature engineering.

Validation happens in three layers, and it is worth being precise about which layer catches
what, because only the first is the FHIR specification talking:

1. Structural conformance. ``fhir.resources`` carries models generated from the published
   R4B StructureDefinitions. Validating against ``Patient`` enforces the element names, the
   element types, cardinality, the primitive patterns for ``id``, ``date`` and the rest, and
   rejects any element the resource does not define.
2. Required value set bindings. The generated model types ``Patient.gender`` as a plain
   ``code``, so it accepts any string. R4B binds that element to AdministrativeGender with
   binding strength "required", so the value set is checked here.
3. The HealthAlliance ingestion profile. R4B Patient has no required elements at all, so
   ``{"resourceType": "Patient"}`` is a conformant Patient. This project cannot build a
   feature row without an id, a gender and a birth date, so it requires them. That is a local
   profile decision, not a FHIR rule, and it is labelled as such in the error messages.

What is still not done: no terminology server is consulted for example or preferred bindings,
no StructureDefinition beyond the base Patient is applied, no Bundle or reference resolution,
and no invariant expressed in FHIRPath is evaluated.
"""

import hashlib
import json
from collections.abc import Mapping
from datetime import date, datetime, timezone
from typing import Any

import numpy as np
import pandas as pd
from pydantic import ValidationError

FEATURE_COLUMNS = [
    "age",
    "num_conditions",
    "num_medications",
    "recent_encounters",
    "gender_encoded",
]

# The FHIR release whose StructureDefinitions back the structural layer. R4B is the R4
# maintenance release and is what fhir.resources ships as its R4 line.
FHIR_RELEASE = "R4B"
FHIR_RESOURCE_TYPE = "Patient"

# Layer 2: the AdministrativeGender value set, binding strength "required".
FHIR_GENDERS = ("male", "female", "other", "unknown")
# The FHIR id type is [A-Za-z0-9\-\.]{1,64}. The generated model enforces the character class
# but not the 64 character bound, so the length is checked here.
FHIR_ID_MAX_LENGTH = 64

# Layer 3: the ingestion profile. These elements are optional in FHIR and required here.
FHIR_REQUIRED_FIELDS = ["resourceType", "id", "gender", "birthDate"]
EARLIEST_PLAUSIBLE_BIRTH_YEAR = 1870

_patient_model: Any = None


def _fhir_patient_model() -> Any:
    """Return the generated R4B Patient model, importing it on first use.

    Building the generated models costs about 20 seconds of CPU. Importing them at module
    import time made every process that touches src.data pay that before it could do anything,
    which was long enough for the Kubernetes liveness probe to kill an API pod during startup.
    Only the ingest path needs the model, so it is loaded when that path is first taken.
    """
    global _patient_model
    if _patient_model is None:
        from fhir.resources.R4B.patient import Patient

        _patient_model = Patient
    return _patient_model


def load_patient_data(filepath: str) -> pd.DataFrame:
    """Read a patient CSV into a DataFrame."""
    return pd.read_csv(filepath)


def preprocess_features(df: pd.DataFrame) -> pd.DataFrame:
    """Encode gender and return only the known feature columns, missing values filled with zero."""
    df = df.copy()
    if "gender" in df.columns:
        df["gender_encoded"] = (df["gender"].str.lower() == "male").astype(int)
    return df[[c for c in FEATURE_COLUMNS if c in df.columns]].fillna(0)


def _format_pydantic_error(error: Mapping[str, Any]) -> str:
    """Turn one pydantic error from the generated FHIR model into a readable line."""
    location = ".".join(str(part) for part in error.get("loc", ()) if part != "__root__")
    message = error.get("msg", "is invalid")
    if not location or location == "resource_type":
        return f"structure: {message}"
    return f"element '{location}': {message}"


def validate_fhir_structure(record: Any) -> list[str]:
    """Layer 1 only: validate against the generated R4B Patient StructureDefinition.

    Returns a list of structural problems. An empty list means the resource is a conformant
    Patient, which is not the same as being acceptable for ingestion. See
    :func:`validate_fhir_patient` for the full check.
    """
    if not isinstance(record, dict):
        return ["record must be a JSON object"]
    if record.get("resourceType") != FHIR_RESOURCE_TYPE:
        got = record.get("resourceType")
        return [f"structure: resourceType must be '{FHIR_RESOURCE_TYPE}', got '{got}'"]
    try:
        _fhir_patient_model().model_validate(record)
    except ValidationError as exc:
        return [_format_pydantic_error(error) for error in exc.errors()]
    except (TypeError, ValueError) as exc:
        return [f"structure: {exc}"]
    return []


def _parsed_birth_date(record: dict[str, Any]) -> date | None:
    """The birthDate as a date, or None when it is absent or not a full date."""
    raw = record.get("birthDate")
    if not isinstance(raw, str):
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        # A FHIR date may be YYYY or YYYY-MM. Those are conformant and carry no day, so the
        # plausibility checks below use the earliest day the value could mean.
        for fmt in ("%Y-%m", "%Y"):
            try:
                return datetime.strptime(raw, fmt).date()
            except ValueError:
                continue
    return None


def validate_fhir_patient(record: Any) -> list[str]:
    """Validate one Patient resource for ingestion and return every problem found.

    An empty list means the record is accepted. The three layers are described at the top of
    this module: structural conformance to R4B, the required AdministrativeGender binding, and
    the HealthAlliance ingestion profile.
    """
    if not isinstance(record, dict):
        return ["record must be a JSON object"]

    # Layer 1. A structurally broken resource is not worth checking further, because the
    # remaining layers would be reading elements whose types are already wrong.
    structural = validate_fhir_structure(record)
    if structural:
        return structural

    errors: list[str] = []

    # Layer 2: spec rules the generated model does not enforce.
    gender = record.get("gender")
    if gender is not None and str(gender).lower() not in FHIR_GENDERS:
        errors.append(
            f"element 'gender': '{gender}' is not in the AdministrativeGender value set "
            f"({', '.join(FHIR_GENDERS)})"
        )

    identifier = record.get("id")
    if isinstance(identifier, str) and len(identifier) > FHIR_ID_MAX_LENGTH:
        errors.append(
            f"element 'id': the FHIR id type allows at most {FHIR_ID_MAX_LENGTH} characters, "
            f"got {len(identifier)}"
        )

    # Layer 3: the ingestion profile.
    for field in FHIR_REQUIRED_FIELDS:
        if record.get(field) is None:
            errors.append(f"profile: '{field}' is required for ingestion")

    birth_date = _parsed_birth_date(record)
    if birth_date is not None:
        if birth_date > datetime.now(timezone.utc).date():
            errors.append(f"profile: birthDate '{record['birthDate']}' is in the future")
        elif birth_date.year < EARLIEST_PLAUSIBLE_BIRTH_YEAR:
            errors.append(f"profile: birthDate '{record['birthDate']}' is implausibly early")

    return errors


def validate_fhir_record(record: Any) -> bool:
    """Return True when the record passes every layer of :func:`validate_fhir_patient`."""
    return not validate_fhir_patient(record)


def payload_hash(record: Mapping[str, Any]) -> str:
    """Stable SHA-256 of a resource, so the same payload hashes the same everywhere.

    Keys are sorted and separators are fixed, so two encodings of the same resource produce
    one hash. The API and the Airflow DAG both use this, which is what lets a row written by
    one be recognised as the same payload by the other.
    """
    canonical = json.dumps(record, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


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
