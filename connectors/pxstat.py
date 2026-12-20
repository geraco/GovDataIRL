"""CSO PxStat / PX-Web connector — JSON-stat (1.0 as served by CSO, and 2.0).

PxStat payloads look like:
{"dataset": {"dimension": {"id": ["STATISTIC", "TLIST(A1)", ...],
                           "size": [2, 10, ...],
                           "STATISTIC": {"label": ..., "category": {...}}, ...},
             "value": [123, 456, null, ...]}}

JSON-stat 1.0 puts "id" and "size" inside "dimension"; 2.0 puts them on the
dataset. Both are accepted.

Dimensions are unpivoted into a tidy long-format dataframe: one row per value,
one column per dimension (named by its human label, not its CSO code). When a
table carries several statistics (e.g. a count and a percentage) only the first
is kept: mixing units in one value column would make every mean and trend
meaningless. That column is named after the statistic.
"""
import httpx
import pandas as pd

from .base import Connector, NotNarrable, source_notes

MAX_BYTES = 15 * 1024 * 1024   # refuse payloads bigger than this before parsing
MAX_CELLS = 250_000            # refuse cubes bigger than this before unpivoting


def _download(url: str) -> bytes:
    """Stream the payload and stop at MAX_BYTES so a huge cube can't exhaust memory."""
    chunks, total = [], 0
    with httpx.stream("GET", url, timeout=30, follow_redirects=True) as resp:
        resp.raise_for_status()
        declared = resp.headers.get("content-length")
        if declared and int(declared) > MAX_BYTES:
            raise NotNarrable(f"cube too large ({int(declared) // 1_000_000} MB)")
        for chunk in resp.iter_bytes():
            total += len(chunk)
            if total > MAX_BYTES:
                raise NotNarrable(f"cube too large (over {MAX_BYTES // 1_000_000} MB)")
            chunks.append(chunk)
    return b"".join(chunks)


def _column_names(dim_ids: list[str], dimension: dict) -> list[str]:
    """Human dimension labels, made unique and kept clear of the reserved 'value'."""
    names, seen = [], set()
    for dim_id in dim_ids:
        name = (dimension[dim_id].get("label") or dim_id).strip()
        if name.lower() == "value" or name in seen:
            name = f"{name} ({dim_id})"
        seen.add(name)
        names.append(name)
    return names


def _category_labels(category: dict) -> list[str]:
    index = category.get("index")
    label_map = category.get("label", {})
    if isinstance(index, dict):
        keys = sorted(index, key=lambda k: index[k])
    elif isinstance(index, list):
        keys = index
    else:
        keys = list(label_map.keys())
    return [label_map.get(k, k) for k in keys]


class PxStatConnector(Connector):
    shape = "pxstat"

    def fetch(self, resource: dict, package: dict, limit: int | None = None, **_):
        url = resource.get("url", "")
        try:
            payload = httpx.Response(200, content=_download(url)).json()
        except NotNarrable:
            raise
        except Exception as e:
            raise NotNarrable(f"pxstat fetch failed: {e}")

        dataset = payload.get("dataset", payload)
        dimension = dataset.get("dimension")
        values = dataset.get("value")
        if not isinstance(dimension, dict) or not isinstance(values, list):
            raise NotNarrable("payload is not a recognisable JSON-stat dataset")
        dim_ids = dataset.get("id") or dimension.get("id")
        sizes = dataset.get("size") or dimension.get("size")
        if not (dim_ids and sizes and len(dim_ids) == len(sizes)):
            raise NotNarrable("JSON-stat payload has no dimension ids/sizes")

        cells = 1
        for s in sizes:
            cells *= s
        if cells > MAX_CELLS:
            raise NotNarrable(f"cube too large ({cells:,} cells)")
        if cells != len(values):
            raise NotNarrable("JSON-stat size does not match the number of values")

        names = _column_names(dim_ids, dimension)
        labels = [_category_labels(dimension[d]["category"]) for d in dim_ids]
        index = pd.MultiIndex.from_product(labels, names=names)
        df = pd.DataFrame({"value": values}, index=index).reset_index()
        df = df[df["value"].notna()]

        value_name = "Value"
        if "STATISTIC" in dim_ids:
            stat_col = names[dim_ids.index("STATISTIC")]
            stats = labels[dim_ids.index("STATISTIC")]
            value_name = stats[0]
            df = df[df[stat_col] == stats[0]].drop(columns=[stat_col])
        df = df.rename(columns={"value": value_name})

        if limit:
            df = df.head(limit)
        if len(df) < 5:
            raise NotNarrable("too few non-null JSON-stat values to be narratable")
        return df.reset_index(drop=True), source_notes(resource, package)
