"""Offline tests for T017: fixed bytes reproducing real quirks, no network."""
import io
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from connectors import csv_connector, detect_shape
from connectors.base import NotNarrable
from discovery.probe import MAX_CSV_PER_PACKAGE, select_resources

BODY = "year,county,total\n" + "\n".join(f"{2000 + i},Cork,{i * 10}" for i in range(8)) + "\n"


def _fetch(monkeypatch, data: bytes, charset: str = ""):
    monkeypatch.setattr(csv_connector, "_download", lambda url: (data, charset))
    return csv_connector.CsvConnector().fetch({"url": "http://x/a.csv"}, {})


def test_plain_csv(monkeypatch):
    df, _ = _fetch(monkeypatch, BODY.encode())
    assert list(df.columns) == ["year", "county", "total"] and len(df) == 8


def test_utf8_bom_is_stripped_from_the_first_column(monkeypatch):
    df, _ = _fetch(monkeypatch, b"\xef\xbb\xbf" + BODY.encode())
    assert df.columns[0] == "year"


def test_latin1_text_is_decoded(monkeypatch):
    body = BODY.replace("Cork", "Dún Laoghaire").encode("latin-1")
    df, _ = _fetch(monkeypatch, body, charset="iso-8859-1")
    assert "Dún Laoghaire" in set(df["county"])


def test_undeclared_cp1252_falls_back(monkeypatch):
    df, _ = _fetch(monkeypatch, BODY.replace("Cork", "Béal").encode("cp1252"))
    assert "Béal" in set(df["county"])


def test_preamble_lines_before_header_are_skipped(monkeypatch):
    pre = "Station Name: BOHERBOE\nStation Height: 82 M\n\n"   # Met Éireann style
    df, _ = _fetch(monkeypatch, (pre + BODY).encode())
    assert list(df.columns) == ["year", "county", "total"] and len(df) == 8


def test_semicolon_delimiter(monkeypatch):
    df, _ = _fetch(monkeypatch, BODY.replace(",", ";").encode())
    assert list(df.columns) == ["year", "county", "total"]


def test_single_csv_inside_zip(monkeypatch):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("data.csv", BODY)
    df, _ = _fetch(monkeypatch, buf.getvalue())
    assert len(df) == 8


def test_zip_with_two_csvs_is_rejected(monkeypatch):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("a.csv", BODY)
        z.writestr("b.csv", BODY)
    with pytest.raises(NotNarrable, match="expected 1"):
        _fetch(monkeypatch, buf.getvalue())


@pytest.mark.parametrize("data,match", [
    (b"<!DOCTYPE html><html>Not found</html>", "not a CSV"),
    (b"", "empty"),
    (b"year,county\n2000,Cork\n2001,Kerry\n", "too few rows"),
    (b"only one column\n1\n2\n3\n4\n5\n6\n", "no delimited table|fewer than 2"),
])
def test_unusable_files_are_rejected(monkeypatch, data, match):
    with pytest.raises(NotNarrable, match=match):
        _fetch(monkeypatch, data)


def test_oversized_download_is_rejected_not_truncated(monkeypatch):
    class Resp:
        status_code = 200
        headers = {"content-length": str(csv_connector.MAX_BYTES + 1), "content-type": "text/csv"}
        def raise_for_status(self): pass
        def iter_bytes(self): raise AssertionError("must not start downloading a declared-oversize file")
        def __enter__(self): return self
        def __exit__(self, *a): return False
    monkeypatch.setattr(csv_connector.httpx, "stream", lambda *a, **k: Resp())
    with pytest.raises(NotNarrable, match="too large"):
        csv_connector._download("http://x/big.csv")


def test_http_error_becomes_not_narrable(monkeypatch):
    def boom(*a, **k):
        raise csv_connector.httpx.ConnectError("dead link")
    monkeypatch.setattr(csv_connector.httpx, "stream", boom)
    with pytest.raises(NotNarrable, match="csv fetch failed"):
        csv_connector._download("http://x/a.csv")


@pytest.mark.parametrize("res,shape", [
    ({"format": "CSV", "url": "https://opendata.x.ie/files/data.csv"}, "csv"),
    ({"format": "", "url": "https://x.ie/data.csv?download=1"}, "csv"),
    ({"format": "CSV", "url": "https://x.ie/api/export"}, "csv"),                       # 'api' in URL must not win
    ({"format": "CSV", "url": "https://ws.cso.ie/PxStat.Data/ABC/CSV/1.0/en"}, "pxstat"),
    ({"format": "CSV", "url": "https://x.ie/a.csv", "datastore_active": True}, "datastore"),
    ({"format": "CSV", "url": "https://x.ie/arcgis/rest/services/a/FeatureServer"}, "arcgis"),
    ({"format": "JSON", "url": "https://x.ie/data.json"}, "generic_json"),
])
def test_shape_routing(res, shape):
    assert detect_shape(res) == shape


def test_dead_datastore_dump_falls_back_to_the_csv_file(monkeypatch):
    import connectors
    monkeypatch.setattr(connectors.CONNECTORS["datastore"], "fetch",
                        lambda *a, **k: (_ for _ in ()).throw(NotNarrable("dump 404")))
    monkeypatch.setattr(csv_connector, "_download", lambda url: (BODY.encode(), ""))
    df, _ = connectors.fetch({"id": "r", "format": "CSV", "url": "http://x/a.csv", "datastore_active": True}, {})
    assert len(df) == 8
    # A non-CSV datastore resource must still fail rather than be misread as CSV.
    with pytest.raises(NotNarrable, match="dump 404"):
        connectors.fetch({"id": "r", "format": "JSON", "url": "http://x/api", "datastore_active": True}, {})


def test_dataset_without_a_time_field_cannot_pass_the_gate():
    from config import INTERESTINGNESS_THRESHOLD
    from discovery.scoring import score
    best_without_time = score({"reachable": True, "has_numeric": True, "has_categorical": True,
                               "has_temporal": False, "row_estimate": 200, "col_estimate": 8})
    with_time = score({"reachable": True, "has_numeric": True, "has_categorical": True,
                       "has_temporal": True, "row_estimate": 200, "col_estimate": 8})
    assert best_without_time < INTERESTINGNESS_THRESHOLD <= with_time


def test_csv_resources_are_capped_per_package():
    pkg = {"resources": [{"format": "CSV", "url": f"https://x.ie/{i}.csv"} for i in range(30)]}
    assert len(select_resources(pkg)) == MAX_CSV_PER_PACKAGE
