from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from src.data import (
    FHIR_RELEASE,
    parse_institution_data,
    preprocess_features,
    validate_fhir_patient,
    validate_fhir_record,
    validate_fhir_structure,
)

VALID_PATIENT = {
    "resourceType": "Patient",
    "id": "dkfz-001",
    "gender": "male",
    "birthDate": "1960-01-01",
}


def test_preprocess_features_returns_expected_columns():
    df = pd.DataFrame(
        {
            "age": [45, 60],
            "num_conditions": [2, 3],
            "num_medications": [1, 6],
            "recent_encounters": [2, 5],
            "gender": ["male", "female"],
        }
    )
    result = preprocess_features(df)
    assert "gender_encoded" in result.columns
    assert "gender" not in result.columns
    assert list(result["gender_encoded"]) == [1, 0]


def test_preprocess_features_fills_missing_with_zero():
    df = pd.DataFrame({"age": [50], "num_conditions": [None]})
    assert preprocess_features(df)["num_conditions"].iloc[0] == 0


def test_preprocess_features_only_returns_known_feature_cols():
    df = pd.DataFrame({"age": [30], "unknown_column": ["value"], "num_conditions": [1]})
    assert "unknown_column" not in preprocess_features(df).columns


def test_validate_fhir_record_valid():
    record = {
        "resourceType": "Patient",
        "id": "dkfz-001",
        "gender": "male",
        "birthDate": "1960-01-01",
    }
    assert validate_fhir_record(record) is True


def test_validate_fhir_record_missing_gender():
    assert (
        validate_fhir_record(
            {"resourceType": "Patient", "id": "dkfz-002", "birthDate": "1960-01-01"}
        )
        is False
    )


def test_validate_fhir_record_missing_id():
    assert (
        validate_fhir_record(
            {"resourceType": "Patient", "gender": "female", "birthDate": "1960-01-01"}
        )
        is False
    )


def test_validate_fhir_record_empty_dict():
    assert validate_fhir_record({}) is False


def test_validate_fhir_record_all_fields_present():
    record = {
        "resourceType": "Patient",
        "id": "embl-999",
        "gender": "other",
        "birthDate": "1990-06-15",
    }
    assert validate_fhir_record(record) is True


def test_parse_institution_data_returns_dataframe():
    records = [
        {"resourceType": "Patient", "id": "ukhd-001", "gender": "male", "birthDate": "1955-03-10"},
        {
            "resourceType": "Patient",
            "id": "ukhd-002",
            "gender": "female",
            "birthDate": "1970-07-22",
        },
    ]
    df = parse_institution_data("ukhd", records)
    assert isinstance(df, pd.DataFrame)
    assert len(df) == 2
    assert list(df["institution"]) == ["ukhd", "ukhd"]


def test_parse_institution_data_skips_invalid_records():
    records = [
        {"resourceType": "Patient", "id": "dkfz-001", "gender": "male", "birthDate": "1960-01-01"},
        {"id": "dkfz-002"},
    ]
    assert len(parse_institution_data("dkfz", records)) == 1


def test_parse_institution_data_empty_records():
    df = parse_institution_data("embl", [])
    assert isinstance(df, pd.DataFrame)
    assert len(df) == 0


# --- FHIR R4 Patient validation ---------------------------------------------------------------


def test_valid_patient_produces_no_errors():
    assert validate_fhir_patient(VALID_PATIENT) == []


@pytest.mark.parametrize("field", ["id", "gender", "birthDate"])
def test_each_profile_required_field_is_enforced(field):
    """These elements are optional in FHIR. The ingestion profile requires them."""
    record = {k: v for k, v in VALID_PATIENT.items() if k != field}
    errors = validate_fhir_patient(record)
    assert any(f"profile: '{field}' is required for ingestion" == e for e in errors)


def test_a_bare_patient_is_structurally_conformant_but_not_ingestable():
    """R4B Patient has no required elements, so the two layers must disagree here."""
    bare = {"resourceType": "Patient"}
    assert validate_fhir_structure(bare) == []
    errors = validate_fhir_patient(bare)
    assert len(errors) == 3
    assert all(e.startswith("profile:") for e in errors)


def test_null_required_field_is_treated_as_missing():
    errors = validate_fhir_patient({**VALID_PATIENT, "gender": None})
    assert any("profile: 'gender' is required for ingestion" == e for e in errors)


def test_wrong_resource_type_is_rejected():
    errors = validate_fhir_patient({**VALID_PATIENT, "resourceType": "Observation"})
    assert any("resourceType must be 'Patient'" in e for e in errors)


@pytest.mark.parametrize("bad_id", ["", "has spaces", "under_score", "x" * 65, 12345])
def test_ids_outside_the_fhir_id_type_are_rejected(bad_id):
    errors = validate_fhir_patient({**VALID_PATIENT, "id": bad_id})
    assert any("'id'" in e for e in errors), errors


@pytest.mark.parametrize("gender", ["male", "female", "other", "unknown", "Male"])
def test_administrative_gender_value_set_is_accepted(gender):
    assert validate_fhir_patient({**VALID_PATIENT, "gender": gender}) == []


@pytest.mark.parametrize("gender", ["M", "f", "man", ""])
def test_codes_outside_the_gender_value_set_are_rejected(gender):
    errors = validate_fhir_patient({**VALID_PATIENT, "gender": gender})
    assert any("'gender'" in e for e in errors), errors


def test_gender_of_the_wrong_type_is_caught_structurally():
    errors = validate_fhir_patient({**VALID_PATIENT, "gender": 1})
    assert errors == ["element 'gender': Input should be a valid string"]


@pytest.mark.parametrize("birth_date", ["1960", "1960-01", "1960-01-01"])
def test_all_three_fhir_date_precisions_are_accepted(birth_date):
    assert validate_fhir_patient({**VALID_PATIENT, "birthDate": birth_date}) == []


@pytest.mark.parametrize(
    "birth_date", ["01/01/1960", "1960-13-01", "1960-02-30", "yesterday", "19600101"]
)
def test_malformed_dates_are_rejected(birth_date):
    errors = validate_fhir_patient({**VALID_PATIENT, "birthDate": birth_date})
    assert any("'birthDate'" in e for e in errors), errors


def test_future_birth_date_is_rejected():
    future = (datetime.now(timezone.utc) + timedelta(days=1)).date().isoformat()
    errors = validate_fhir_patient({**VALID_PATIENT, "birthDate": future})
    assert any("in the future" in e for e in errors)


def test_implausibly_early_birth_date_is_rejected():
    errors = validate_fhir_patient({**VALID_PATIENT, "birthDate": "1500-01-01"})
    assert any("implausibly early" in e for e in errors)


def test_non_object_records_are_rejected():
    assert validate_fhir_patient("not a record") == ["record must be a JSON object"]


def test_every_structural_problem_is_reported_not_just_the_first():
    errors = validate_fhir_patient(
        {"resourceType": "Patient", "id": "bad id", "gender": 1, "name": "Smith"}
    )
    assert len(errors) >= 3, errors
    assert all(e.startswith("element ") for e in errors)


def test_every_profile_problem_is_reported_not_just_the_first():
    errors = validate_fhir_patient({"resourceType": "Patient"})
    assert len(errors) == 3, errors


def test_structural_failure_short_circuits_the_later_layers():
    """A resource whose types are already wrong is not worth profile checking."""
    errors = validate_fhir_patient({"resourceType": "Patient", "gender": 1})
    assert errors == ["element 'gender': Input should be a valid string"]
    assert not any("profile:" in e for e in errors)


def test_id_longer_than_the_fhir_bound_is_rejected():
    """The generated model checks the id character class but not its 64 character bound."""
    errors = validate_fhir_patient({**VALID_PATIENT, "id": "x" * 65})
    assert any("at most 64 characters" in e for e in errors), errors
    assert validate_fhir_patient({**VALID_PATIENT, "id": "x" * 64}) == []


def test_the_validated_release_is_recorded():
    assert FHIR_RELEASE == "R4B"


def test_validate_fhir_record_is_the_boolean_view_of_the_same_check():
    assert validate_fhir_record(VALID_PATIENT) is True
    assert validate_fhir_record({**VALID_PATIENT, "gender": "M"}) is False


# --- The validated resource really is the R4 Patient ------------------------------------------

# The element list of Patient as published in FHIR R4 (4.0.1). R4B is the maintenance release
# of R4 and did not change Patient, so this list is also the R4B element list. Asserting it
# here means the claim "validated against the FHIR R4 Patient resource" is checkable rather
# than a matter of trusting a package name.
R4_PATIENT_ELEMENTS = {
    # Resource and DomainResource base
    "id",
    "meta",
    "implicitRules",
    "language",
    "text",
    "contained",
    "extension",
    "modifierExtension",
    # Patient
    "identifier",
    "active",
    "name",
    "telecom",
    "gender",
    "birthDate",
    "deceasedBoolean",
    "deceasedDateTime",
    "address",
    "maritalStatus",
    "multipleBirthBoolean",
    "multipleBirthInteger",
    "photo",
    "contact",
    "communication",
    "generalPractitioner",
    "managingOrganization",
    "link",
}


def _declared_elements():
    from src.data import _fhir_patient_model

    fields = _fhir_patient_model().model_fields
    # __ext fields carry the primitive extensions for an element, and fhir_comments is a
    # serialisation helper. Neither is an element of the resource.
    return {
        name
        for name in fields
        if not name.endswith("__ext") and name not in {"fhir_comments", "resource_type"}
    }


def test_the_validated_model_carries_exactly_the_r4_patient_elements():
    assert _declared_elements() == R4_PATIENT_ELEMENTS


@pytest.mark.parametrize("element", sorted(R4_PATIENT_ELEMENTS))
def test_every_r4_patient_element_is_accepted(element):
    """A record may carry any element the resource defines without being rejected for it."""
    from src.data import validate_fhir_structure

    errors = validate_fhir_structure({"resourceType": "Patient", element: None})
    assert errors == [], errors
