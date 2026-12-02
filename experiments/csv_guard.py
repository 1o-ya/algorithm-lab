"""Single-file CSV column converter for an explicitly agreed customer contract.

Edit EMBEDDED_CONTRACT for each delivery. Do not open untrusted CSV output in
spreadsheet software without separately checking for formula injection.
"""

import argparse
import csv
import hashlib
import io
import json
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence


@dataclass(frozen=True)
class ColumnSpec:
    target: str
    sources: tuple[str, ...]


@dataclass(frozen=True)
class CsvContract:
    columns: tuple[ColumnSpec, ...]
    max_input_bytes: int


@dataclass(frozen=True)
class TransformResult:
    csv_bytes: bytes
    row_count: int
    source_indices: tuple[int, ...]
    input_sha256: str
    output_sha256: str


class GuardError(ValueError):
    def __init__(self, code: str, row_number: int | None = None) -> None:
        self.code = code
        self.row_number = row_number
        super().__init__(code)


EMBEDDED_CONTRACT = CsvContract(
    columns=(
        ColumnSpec("id", ("customer_id",)),
        ColumnSpec("amount", ("amount_yen",)),
        ColumnSpec("date", ("created",)),
    ),
    max_input_bytes=16 * 1024 * 1024,
)


def validate_contract(contract: CsvContract) -> None:
    if (type(contract.max_input_bytes) is not int or contract.max_input_bytes < 1
            or not isinstance(contract.columns, tuple) or not contract.columns):
        raise GuardError("invalid_contract")
    targets: set[str] = set()
    sources: set[str] = set()
    for column in contract.columns:
        if (not isinstance(column, ColumnSpec)
                or not isinstance(column.target, str) or not column.target.strip()
                or column.target in targets or not isinstance(column.sources, tuple)
                or not column.sources):
            raise GuardError("invalid_contract")
        targets.add(column.target)
        for source in column.sources:
            if not isinstance(source, str) or not source.strip() or source in sources:
                raise GuardError("invalid_contract")
            sources.add(source)


def _source_indices(header: list[str], contract: CsvContract) -> tuple[int, ...]:
    if not header or any(not name.strip() for name in header):
        raise GuardError("empty_header", 1)
    if len(header) != len(set(header)):
        raise GuardError("duplicate_header", 1)
    indices: list[int] = []
    for column in contract.columns:
        matches = [index for index, name in enumerate(header) if name in column.sources]
        if len(matches) > 1:
            raise GuardError("ambiguous_alias", 1)
        if not matches:
            raise GuardError("missing_column", 1)
        indices.append(matches[0])
    if len(header) != len(contract.columns):
        raise GuardError("unknown_header", 1)
    return tuple(indices)


def _read_and_write(text: str, contract: CsvContract) -> tuple[str, int, tuple[int, ...]]:
    source = io.StringIO(text, newline="")
    reader = csv.reader(source, delimiter=",", strict=True)
    output = io.StringIO(newline="")
    writer = csv.writer(output, delimiter=",", lineterminator="\n")
    prior_field_limit = csv.field_size_limit()
    csv.field_size_limit(max(prior_field_limit, contract.max_input_bytes))
    try:
        header = next(reader)
        indices = _source_indices(header, contract)
        writer.writerow([column.target for column in contract.columns])
        row_count = 0
        for row in reader:
            if len(row) != len(header):
                raise GuardError("row_width_mismatch", row_count + 2)
            writer.writerow([row[index] for index in indices])
            row_count += 1
    except StopIteration as exc:
        raise GuardError("empty_header", 1) from exc
    except csv.Error as exc:
        raise GuardError("malformed_csv", reader.line_num or 1) from exc
    finally:
        csv.field_size_limit(prior_field_limit)
    return output.getvalue(), row_count, indices


def convert_csv(data: bytes, contract: CsvContract) -> TransformResult:
    validate_contract(contract)
    if len(data) > contract.max_input_bytes:
        raise GuardError("oversize_input")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise GuardError("invalid_utf8") from exc
    output, row_count, indices = _read_and_write(text, contract)
    csv_bytes = output.encode("utf-8")
    return TransformResult(
        csv_bytes=csv_bytes,
        row_count=row_count,
        source_indices=indices,
        input_sha256=hashlib.sha256(data).hexdigest(),
        output_sha256=hashlib.sha256(csv_bytes).hexdigest(),
    )


def publish_output(path: Path, data: bytes) -> None:
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", prefix=".csv-guard-", suffix=".tmp",
            dir=path.parent, delete=False,
        ) as handle:
            temporary = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _read_bounded(path: Path, limit: int) -> bytes:
    with path.open("rb") as source:
        return source.read(limit + 1)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    try:
        validate_contract(EMBEDDED_CONTRACT)
        result = convert_csv(
            _read_bounded(args.input, EMBEDDED_CONTRACT.max_input_bytes),
            EMBEDDED_CONTRACT,
        )
        publish_output(args.output, result.csv_bytes)
    except GuardError as exc:
        print(json.dumps({"code": exc.code, "row_number": exc.row_number}), file=sys.stderr)
        return 2
    except FileExistsError:
        print(json.dumps({"code": "existing_destination"}), file=sys.stderr)
        return 3
    except OSError:
        print(json.dumps({"code": "io_error"}), file=sys.stderr)
        return 3
    print(json.dumps({
        "row_count": result.row_count,
        "columns": [column.target for column in EMBEDDED_CONTRACT.columns],
        "input_sha256": result.input_sha256,
        "output_sha256": result.output_sha256,
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
