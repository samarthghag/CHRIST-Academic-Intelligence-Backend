from app.import_validation import validate_rows


def test_valid_rows_and_zero():
    rows, errors = validate_rows([{"register_number": "S1", "mark": "0"}], {"S1"}, 40)
    assert not errors and rows[0]["mark"] == 0


def test_any_error_prevents_partial_validated_batch():
    rows, errors = validate_rows([{"register_number": "S1", "mark": 20}, {"register_number": "S2", "mark": 41}], {"S1", "S2"}, 40)
    assert rows == [] and errors[0][0] == 3


def test_duplicate_missing_and_unknown():
    _, errors = validate_rows([{"register_number": "S1", "mark": ""}, {"register_number": "S1", "mark": 1}, {"register_number": "S2", "mark": 2}], {"S1"}, 40)
    assert len(errors) == 3
