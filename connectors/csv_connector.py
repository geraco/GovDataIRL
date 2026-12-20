"""CSV connector for the ~7,300 non-CSO CSV resources on data.gov.ie.

Real-world CSVs are messy. This copes with what a survey of 40 random
resources turned up:
  - a UTF-8 byte-order mark, and Latin-1 / cp1252 text (declared or not)
  - a single CSV wrapped in a zip, served as if it were a CSV
  - metadata lines before the real header (Met Éireann: "Station Name: ...")
  - semicolon / tab / pipe delimiters
  - HTML error pages and dead links served in place of the file
  - servers that ignore Range requests, and files up to tens of MB

Files over MAX_BYTES are rejected rather than truncated: the first N rows of a
time series would produce statistics and a period label that look complete and
are not (ADR-006).
"""
import csv
import io
import zipfile
from collections import Counter

import httpx
import pandas as pd

from .base import Connector, NotNarrable, source_notes

MAX_BYTES = 15 * 1024 * 1024
MIN_ROWS = 5
DELIMITERS = [",", ";", "\t", "|"]
_SNIFF_LINES = 60


def _download(url: str) -> tuple[bytes, str]:
    """Stream the file, stopping at MAX_BYTES. Returns (bytes, declared charset)."""
    chunks, total = [], 0
    try:
        with httpx.stream("GET", url, timeout=30, follow_redirects=True) as resp:
            resp.raise_for_status()
            declared = resp.headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > MAX_BYTES:
                raise NotNarrable(f"file too large ({int(declared) // 1_000_000} MB)")
            content_type = resp.headers.get("content-type", "").lower()
            charset = content_type.split("charset=")[1].split(";")[0].strip() if "charset=" in content_type else ""
            for chunk in resp.iter_bytes():
                total += len(chunk)
                if total > MAX_BYTES:
                    raise NotNarrable(f"file too large (over {MAX_BYTES // 1_000_000} MB)")
                chunks.append(chunk)
    except NotNarrable:
        raise
    except Exception as e:
        raise NotNarrable(f"csv fetch failed: {type(e).__name__}: {e}")
    return b"".join(chunks), charset


def _unzip(data: bytes) -> bytes:
    """A zip served as a CSV: use its one CSV member, if it has exactly one."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            members = [i for i in z.infolist() if i.filename.lower().endswith(".csv") and not i.is_dir()]
            if len(members) != 1:
                raise NotNarrable(f"zip holds {len(members)} CSV files, expected 1")
            if members[0].file_size > MAX_BYTES:
                raise NotNarrable("zipped file too large")
            return z.read(members[0])
    except zipfile.BadZipFile:
        raise NotNarrable("bad zip file")


def _decode(data: bytes, charset: str) -> str:
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8")
    for enc in (charset, "utf-8", "cp1252", "latin-1"):
        if not enc:
            continue
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    raise NotNarrable("cannot decode text")


def _find_table(text: str) -> tuple[str, int]:
    """Return (delimiter, index of the header line), skipping any preamble.

    For each delimiter, count fields per line over the first lines. The table's
    width is the most common field count of 2 or more; the header is the first
    line with that width. The delimiter that gives the widest table wins."""
    lines = text.splitlines()[:_SNIFF_LINES]
    best = None
    for delim in DELIMITERS:
        counts = [len(next(csv.reader([ln], delimiter=delim), [])) for ln in lines]
        width, freq = Counter(c for c in counts if c >= 2).most_common(1)[0] if any(c >= 2 for c in counts) else (0, 0)
        if freq < 2:
            continue  # a real table repeats its width on at least the header and one row
        header = counts.index(width)
        if best is None or width > best[0]:
            best = (width, delim, header)
    if best is None:
        raise NotNarrable("no delimited table found")
    return best[1], best[2]


class CsvConnector(Connector):
    shape = "csv"

    def fetch(self, resource: dict, package: dict, limit: int | None = None, **_):
        data, charset = _download(resource.get("url", ""))
        if data.startswith(b"PK"):
            data = _unzip(data)
        if not data.strip():
            raise NotNarrable("empty file")
        if data.lstrip()[:15].lower().startswith((b"<!doctype", b"<html", b"<?xml", b"{")):
            raise NotNarrable("not a CSV (HTML/XML/JSON served as CSV)")

        text = _decode(data, charset)
        delim, header_line = _find_table(text)
        try:
            df = pd.read_csv(io.StringIO(text), sep=delim, skiprows=header_line,
                             on_bad_lines="skip", skipinitialspace=True,
                             low_memory=False)  # whole-file type inference: no mixed-type columns
        except Exception as e:
            raise NotNarrable(f"csv parse failed: {type(e).__name__}: {e}")

        df = df.dropna(axis=1, how="all").dropna(axis=0, how="all")
        df.columns = [str(c).strip() for c in df.columns]
        if df.shape[1] < 2:
            raise NotNarrable("fewer than 2 usable columns")
        if len(df) < MIN_ROWS:
            raise NotNarrable("too few rows to be narratable")
        if limit:
            df = df.head(limit)
        return df.reset_index(drop=True), source_notes(resource, package)
