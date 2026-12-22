"""Read tables straight out of a mysqldump file (.sql or .sql.gz).

No MySQL server is needed: the dump's CREATE TABLE statements give the
column names and its extended INSERT statements are parsed row by row.
Only the requested tables are kept in memory. For the mnVibe content
tables that is a few megabytes.
"""

from __future__ import annotations

import gzip
import re
from collections.abc import Iterable, Iterator
from pathlib import Path

_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", "0": "\0", "Z": "\x1a"}
_COLUMN_RE = re.compile(r"\s+`([^`]+)`")
BACKSLASH = chr(92)


def _parse_values(line: str, i: int) -> Iterator[list]:
    """Yield rows from ``VALUES (...),(...);`` starting at index ``i``."""
    n = len(line)
    while i < n:
        while line[i] in " ,\n":
            i += 1
        if line[i] == ";":
            return
        i += 1  # opening "("
        row: list = []
        while True:
            if line.startswith("_binary ", i):
                i += 8
            if line[i] == "'":
                i += 1
                parts = []
                while True:
                    quote = line.find("'", i)
                    slash = line.find(BACKSLASH, i)
                    if slash != -1 and slash < quote:
                        parts.append(line[i:slash])
                        esc = line[slash + 1]
                        parts.append(_ESCAPES.get(esc, esc))
                        i = slash + 2
                        continue
                    parts.append(line[i:quote])
                    i = quote + 1
                    if i < n and line[i] == "'":  # '' inside a string
                        parts.append("'")
                        i += 1
                        continue
                    break
                row.append("".join(parts))
            else:
                j = i
                while line[j] not in ",)":
                    j += 1
                token = line[i:j].strip()
                i = j
                if token == "NULL":
                    row.append(None)
                elif re.fullmatch(r"-?\d+", token):
                    row.append(int(token))
                else:
                    row.append(token)  # decimals stay strings, e.g. "20.00"
            if line[i] == ",":
                i += 1
                continue
            i += 1  # closing ")"
            break
        yield row


def read_tables(path: str | Path, wanted: Iterable[str]) -> dict[str, list[dict]]:
    """Return ``{table: [row dict, ...]}`` for each wanted table in the dump."""
    wanted = set(wanted)
    path = Path(path)
    opener = gzip.open if path.suffix == ".gz" else open
    columns: dict[str, list[str]] = {}
    tables: dict[str, list[dict]] = {t: [] for t in wanted}
    current: str | None = None
    with opener(path, "rt", encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("CREATE TABLE"):
                name = line.split("`")[1]
                current = name if name in wanted else None
                if current:
                    columns[current] = []
                continue
            if current and line.startswith(")"):
                current = None
                continue
            if current:
                m = _COLUMN_RE.match(line)
                if m:
                    columns[current].append(m.group(1))
                continue
            if line.startswith("INSERT INTO"):
                name = line.split("`")[1]
                if name in wanted:
                    cols = columns[name]
                    start = line.index(" VALUES ") + 8
                    tables[name].extend(dict(zip(cols, row)) for row in _parse_values(line, start))
    return tables
