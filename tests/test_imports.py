import io
import pytest
from openpyxl import Workbook
from app.imports import read_rows


def test_csv_and_excel_are_parsed():
    assert read_rows("marks.csv", b"register_number,mark\nS1,12\n")[0]["mark"] == "12"
    book = Workbook()
    book.active.append(["register_number", "mark"])
    book.active.append(["S1", 12])
    output = io.BytesIO()
    book.save(output)
    assert read_rows("marks.xlsx", output.getvalue())[0]["mark"] == 12


def test_rejects_wrong_headers_formula_and_unsupported_files():
    for name, data in [("marks.csv", b"student,mark\nS1,12"), ("marks.csv", b"register_number,mark\nS1,=1+1"), ("marks.txt", b"test")]:
        with pytest.raises(ValueError):
            read_rows(name, data)
