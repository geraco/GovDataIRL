"""Universal connector layer — detects resource shape, dispatches to the
matching strategy. See §3.2 / §5.2 of the spec."""
from config import ROW_CAP

from .arcgis import ArcGISConnector
from .base import NotNarrable, is_truncated
from .csv_connector import CsvConnector
from .datastore import DataStoreConnector
from .generic_json import GenericJSONConnector
from .pxstat import PxStatConnector

_WFS_MARKERS = ("service=wfs", "/wfs", "wms?service=wms", "/wms")


def detect_shape(resource: dict) -> str:
    url = (resource.get("url") or "").lower()
    fmt = (resource.get("format") or "").lower()

    if resource.get("datastore_active"):
        return "datastore"
    if "jsonstat" in url or "pxstat" in url or "px-api" in url or "statbank" in url:
        return "pxstat"
    if "featureserver" in url or "mapserver" in url or "arcgis" in url:
        return "arcgis"
    if any(marker in url for marker in _WFS_MARKERS) or fmt in ("wfs", "wms"):
        return "wfs"
    if fmt == "csv" or url.split("?")[0].endswith(".csv"):
        return "csv"
    if fmt in ("json", "api") or url.endswith(".json") or "api" in url:
        return "generic_json"
    return "unknown"


CONNECTORS = {
    "csv": CsvConnector(),
    "datastore": DataStoreConnector(),
    "pxstat": PxStatConnector(),
    "arcgis": ArcGISConnector(),
    "generic_json": GenericJSONConnector(),
}


def fetch(resource: dict, package: dict, **kwargs):
    """Detect shape and fetch. Raises NotNarrable for wfs/unknown/failed shapes."""
    shape = detect_shape(resource)
    connector = CONNECTORS.get(shape)
    if connector is None:
        raise NotNarrable(f"shape '{shape}' has no connector (v1 skips WFS/unknown)")
    try:
        df, notes = connector.fetch(resource, package, **kwargs)
    except NotNarrable:
        # A CSV with datastore_active=true but a dead /datastore/dump endpoint (common on
        # other publishers' CKAN hosts) is still a CSV file: read the file itself.
        if shape == "datastore" and _looks_like_csv(resource):
            return CONNECTORS["csv"].fetch(resource, package, **kwargs)
        raise
    # A datastore dump cut off at the row cap is the first rows only. The CSV
    # file behind it can be sampled evenly across the whole table instead.
    # Probing asks for a handful of rows on purpose, so leave its slices alone.
    full_read = kwargs.get("limit", ROW_CAP) >= ROW_CAP
    if shape == "datastore" and full_read and is_truncated(df) and _looks_like_csv(resource):
        try:
            return CONNECTORS["csv"].fetch(resource, package, **kwargs)
        except NotNarrable:
            pass
    return df, notes


def _looks_like_csv(resource: dict) -> bool:
    return (resource.get("format") or "").lower() == "csv" or (resource.get("url") or "").lower().split("?")[0].endswith(".csv")
