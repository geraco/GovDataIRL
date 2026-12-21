"""Central config, read from environment (.env loaded if present)."""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).parent
DB_PATH = ROOT / "db" / "datagovie.sqlite"
SITE_OUT = ROOT / "docs"  # GitHub Pages (branch-deploy) only serves from / or /docs

CKAN_BASE = "https://data.gov.ie/api/3/action"
CKAN_REQUEST_DELAY_SECONDS = 1.0  # self-throttle during discovery probing

ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY")
ANALYST_MODEL = os.environ.get("ANALYST_MODEL", "claude-sonnet-5-5")

ROW_CAP = 20_000
RECENCY_EXCLUSION_DAYS = 30
# 55 means "must have a time field": without one the best score is 50 (ADR-006).
INTERESTINGNESS_THRESHOLD = 55
CATALOGUE_SAMPLE_SIZE = 40   # new CSO json-stat packages probed per run (T015)
CSV_SAMPLE_SIZE = 30         # new non-CSO CSV packages probed per run (T017)
STALE_REPROBE_SIZE = 60      # oldest-probed packages re-scored per run (T018)
PUBLISHER_MAX_SHARE = 0.5    # no single publisher gets more than this share of picks

NTFY_TOPIC = os.environ.get("NTFY_TOPIC")  # unset = notification skipped
SITE_URL = os.environ.get("SITE_URL", "https://geraco.github.io/GovDataIRL/")  # public root of docs/

SITE_TITLE = "Ireland Open Data Analyst"
ACCENT_COLOUR = "#8B3A2E"  # burnt red — matches the Claude-Design mockup
