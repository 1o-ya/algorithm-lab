import contextlib
import csv
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from typing import cast

from experiments.csv_guard import (
    ColumnSpec, CsvContract, GuardError, convert_csv, main, publish_output,
    validate_contract,
)


CONTRACT = CsvContract(
    columns=(
        ColumnSpec("id", ("customer_id", "client_id")),
        ColumnSpec("amount", ("amount_yen",)),
        ColumnSpec("date", ("created",)),
    ),
    max_input_bytes=1024,
)


def parsed_rows(data: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(data.decode("utf-8"), newline="")))


class CsvGuardTests(unittest.TestCase):
    def assert_rejected(self, data: bytes, code: str,
                        contract: CsvContract = CONTRACT) -> None:
        with self.assertRaises(GuardError) as caught:
            convert_csv(data, contract)
        self.assertEqual(caught.exception.code, code)

    def test_reorder_and_explicit_alias_preserves_literals(self) -> None:
        source = b"created,client_id,amount_yen\n2026-12-02,C-01,1200\n"
        result = convert_csv(source, CONTRACT)
        self.assertEqual(parsed_rows(result.csv_bytes), [
            ["id", "amount", "date"], ["C-01", "1200", "2026-12-02"],
        ])
        self.assertEqual(result.source_indices, (1, 2, 0))
        self.assertEqual(result.row_count, 1)
        self.assertEqual(result.input_sha256, hashlib.sha256(source).hexdigest())
        self.assertEqual(result.output_sha256,
                         hashlib.sha256(result.csv_bytes).hexdigest())

    def test_missing_middle_column_holdout_leaves_no_output(self) -> None:
        source = b"customer_id,created\nC-02,2026-12-02\n"
        self.assert_rejected(source, "missing_column")
        with tempfile.TemporaryDirectory() as directory:
            input_path = Path(directory) / "in.csv"
            output_path = Path(directory) / "out.csv"
            input_path.write_bytes(source)
            with contextlib.redirect_stderr(io.StringIO()) as errors:
                status = main([str(input_path), str(output_path)])
            self.assertEqual(status, 2)
            self.assertEqual(json.loads(errors.getvalue())["code"], "missing_column")
            self.assertFalse(output_path.exists())

    def test_duplicate_unknown_and_ambiguous_headers_are_rejected(self) -> None:
        cases = (
            (b"customer_id,customer_id,created\nA,B,C\n", "duplicate_header"),
            (b"customer_id,amount_yen,created,spare\nA,1,D,X\n", "unknown_header"),
            (b"customer_id,client_id,amount_yen,created\nA,B,1,D\n", "ambiguous_alias"),
            (b"customer_id,,created\nA,1,D\n", "empty_header"),
            (b"Customer_id,amount_yen,created\nA,1,D\n", "missing_column"),
        )
        for source, expected in cases:
            with self.subTest(expected=expected, source=source):
                self.assert_rejected(source, expected)

    def test_short_long_malformed_invalid_utf8_and_oversize_rejected(self) -> None:
        header = b"customer_id,amount_yen,created\n"
        cases = (
            (header + b"C-01,1200\n", "row_width_mismatch"),
            (header + b"C-01,1200,2026-12-02,extra\n", "row_width_mismatch"),
            (header + b'"C-01,1200,2026-12-02\n', "malformed_csv"),
            (header + b"\xff,1200,2026-12-02\n", "invalid_utf8"),
        )
        for source, expected in cases:
            with self.subTest(expected=expected, source=source):
                self.assert_rejected(source, expected)
        self.assert_rejected(header + b"C-01,1200,2026-12-02\n",
                             "oversize_input", CsvContract(CONTRACT.columns, 10))

    def test_bom_quoted_comma_newline_and_header_only(self) -> None:
        source = (b"\xef\xbb\xbfcustomer_id,amount_yen,created\r\n"
                  b'"C,01",1200,"2026-12-02\nverified"\r\n')
        result = convert_csv(source, CONTRACT)
        self.assertEqual(parsed_rows(result.csv_bytes), [
            ["id", "amount", "date"],
            ["C,01", "1200", "2026-12-02\nverified"],
        ])
        self.assertEqual(result.row_count, 1)
        empty = convert_csv(b"customer_id,amount_yen,created\n", CONTRACT)
        self.assertEqual(parsed_rows(empty.csv_bytes), [["id", "amount", "date"]])
        self.assertEqual(empty.row_count, 0)

    def test_large_cell_within_contract_and_field_limit_restored(self) -> None:
        large_cell = b"X" * 200_000
        header = b"customer_id,amount_yen,created\n"
        contract = CsvContract(CONTRACT.columns, 1_000_000)
        prior_field_limit = csv.field_size_limit()
        csv.field_size_limit(1_000)
        try:
            result = convert_csv(header + large_cell + b",1200,2026-12-02\n", contract)
            self.assertEqual(result.csv_bytes,
                             b"id,amount,date\n" + large_cell + b",1200,2026-12-02\n")
            self.assertEqual(result.row_count, 1)
            self.assertEqual(csv.field_size_limit(), 1_000)
            self.assert_rejected(header + b'"' + large_cell, "malformed_csv", contract)
            self.assertEqual(csv.field_size_limit(), 1_000)
        finally:
            csv.field_size_limit(prior_field_limit)

    def test_parser_accepts_bare_quote_inside_unquoted_cell(self) -> None:
        source = b'customer_id,amount_yen,created\nA"B,1200,2026-12-02\n'
        self.assertEqual(parsed_rows(convert_csv(source, CONTRACT).csv_bytes)[1][0],
                         'A"B')

    def test_formula_like_text_is_preserved_not_made_spreadsheet_safe(self) -> None:
        source = b"customer_id,amount_yen,created\n=1+1,1200,2026-12-02\n"
        result = convert_csv(source, CONTRACT)
        self.assertEqual(parsed_rows(result.csv_bytes)[1][0], "=1+1")

    def test_invalid_contracts_fail_before_conversion(self) -> None:
        cases = (
            CsvContract((), 10),
            CsvContract(CONTRACT.columns, 0),
            CsvContract((ColumnSpec("id", ("x",)), ColumnSpec("id", ("y",))), 10),
            CsvContract((ColumnSpec("id", ("x",)), ColumnSpec("name", ("x",))), 10),
            CsvContract((ColumnSpec("id", ("x", "x")),), 10),
            CsvContract((ColumnSpec(" ", ("x",)),), 10),
            CsvContract((ColumnSpec("id", cast(tuple[str, ...], "x")),), 10),
            CsvContract(cast(tuple[ColumnSpec, ...], [ColumnSpec("id", ("x",))]), 10),
        )
        for contract in cases:
            with self.subTest(contract=contract), self.assertRaises(GuardError) as caught:
                validate_contract(contract)
            self.assertEqual(caught.exception.code, "invalid_contract")

    def test_existing_destination_is_unchanged_and_no_temp_remains(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "out.csv"
            output.write_bytes(b"original")
            with self.assertRaises(FileExistsError):
                publish_output(output, b"replacement")
            self.assertEqual(output.read_bytes(), b"original")
            self.assertEqual(sorted(path.name for path in Path(directory).iterdir()),
                             ["out.csv"])

    def test_cli_success_has_receipt_without_source_cells(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "in.csv"
            output = Path(directory) / "out.csv"
            source.write_bytes(b"created,customer_id,amount_yen\n2026-12-02,C-01,1200\n")
            with contextlib.redirect_stdout(io.StringIO()) as receipt:
                status = main([str(source), str(output)])
            self.assertEqual(status, 0)
            self.assertEqual(parsed_rows(output.read_bytes()), [
                ["id", "amount", "date"], ["C-01", "1200", "2026-12-02"],
            ])
            self.assertEqual(json.loads(receipt.getvalue())["row_count"], 1)
            self.assertNotIn("C-01", receipt.getvalue())


if __name__ == "__main__":
    unittest.main()
