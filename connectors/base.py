"""Connector strategy interface. Every connector turns CKAN resource metadata
into (dataframe, source_notes) or raises NotNarrable."""
import numpy as np
import pandas as pd


class NotNarrable(Exception):
    """Raised when a resource can't be turned into a usable dataframe."""


class SourceNotes(dict):
    """source_notes = {url, licence, last_updated, publisher}"""


def source_notes(resource: dict, package: dict) -> dict:
    return {
        "url": resource.get("url", ""),
        "licence": package.get("license_title") or package.get("license_id") or "Unknown",
        "last_updated": package.get("metadata_modified", ""),
        "publisher": (package.get("organization") or {}).get("title", "Unknown"),
    }


def spread_sample(df: pd.DataFrame, limit: int | None) -> pd.DataFrame:
    """At most `limit` rows spread evenly across the table.

    The first rows of a long table are one slice of it: sorted by year, they are
    all the first year, which makes a time series look like a single period."""
    if not limit or len(df) <= limit:
        return df
    positions = np.linspace(0, len(df) - 1, limit).round().astype(int)
    return df.iloc[positions]


def mark_truncated(df: pd.DataFrame) -> pd.DataFrame:
    """Flag a table cut off after its first rows. Its time axis covers only
    wherever the cut fell (Dublin Bikes: 36 hours of a 3-month file), so the
    profiler must not build a trend from it."""
    df.attrs["head_truncated"] = True
    return df


def is_truncated(df: pd.DataFrame) -> bool:
    return bool(df.attrs.get("head_truncated"))


class Connector:
    shape = "base"

    def fetch(self, resource: dict, package: dict) -> tuple[pd.DataFrame, dict]:
        raise NotImplementedError
