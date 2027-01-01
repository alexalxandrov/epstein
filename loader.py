
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
EPSTEIN ARCHIVE
Local-first public-record collection and verification tool.

Python 3.9+
Standard library only.

Features:
- Source registry
- Source availability checks
- HTML discovery crawler
- Candidate URL preflight
- SQLite inventory
- SHA-256 verification
- Duplicate detection
- Resumable downloads
- Retry failed URLs
- Disk space checks
- Read-only SMART checks (optional)
- Monitoring mode

The program does not download suspected illegal intimate material,
CSAM, or other material marked for manual review.
"""

from __future__ import annotations

import os
import re
import sys
import json
import time
import shutil
import hashlib
import sqlite3
import logging
import mimetypes
import subprocess
import urllib.request
import urllib.error
import zipfile
import tempfile
import xml.etree.ElementTree as ET

from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import (
    urljoin,
    urlparse,
    unquote,
    urldefrag,
)
from html.parser import HTMLParser
from email.message import Message


# ============================================================
# CONFIGURATION
# ============================================================

APP_NAME = "EPSTEIN ARCHIVE"
VERSION = "1.2.1"

SCRIPT_DIR = Path(__file__).resolve().parent
ARCHIVE_ROOT = SCRIPT_DIR / "EPSTEIN"
DEFAULT_ARCHIVE = ARCHIVE_ROOT

DATABASE_NAME = "archive.sqlite"
USER_AGENT = "EpsteinArchiveResearchTool/1.0"

REQUEST_TIMEOUT = 25
DOWNLOAD_TIMEOUT = 90

CRAWL_DEPTH = 2
CRAWL_PAGE_LIMIT = 250

CRAWL_DELAY = 0.4
DOWNLOAD_DELAY = 0.3

MONITOR_INTERVAL_HOURS = 6

CHUNK_SIZE = 1024 * 1024
HTML_READ_LIMIT = 5 * 1024 * 1024

# Hard limits protect the archive disk from unbounded or accidental downloads.
MAX_FILE_BYTES = int(os.environ.get("EPSTEIN_MAX_FILE_BYTES", str(8 * 1024**3)))
MIN_FREE_SPACE_BYTES = int(os.environ.get("EPSTEIN_MIN_FREE_SPACE_BYTES", str(20 * 1024**3)))

SAFE_DOCUMENT_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".csv",
    ".txt", ".rtf", ".odt", ".ods", ".ppt", ".pptx", ".json", ".xml",
}
SAFE_DOCUMENT_CONTENT_TYPES = {
    "application/pdf", "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.ms-powerpoint",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/rtf", "text/rtf", "text/plain", "text/csv",
    "application/json", "application/xml", "text/xml",
    "application/vnd.oasis.opendocument.text",
    "application/vnd.oasis.opendocument.spreadsheet",
}

RETRY_ATTEMPTS = 3
RETRY_DELAY = 3

# Never automatically download URLs that appear to point to
# potentially illegal intimate material or sensitive personal data.
MANUAL_REVIEW_PATTERNS = [
    r"child[-_ ]?porn",
    r"child[-_ ]?sexual",
    r"csam",
    r"sexual[-_ ]?abuse[-_ ]?images",
    r"nonconsensual[-_ ]?intimate",
    r"revenge[-_ ]?porn",
]

# URL patterns that are usually not downloadable documents.
IGNORE_EXTENSIONS = {
    ".css", ".js", ".map",
    ".woff", ".woff2", ".ttf",
    ".eot", ".ico",
    ".svg",
}

DOCUMENT_EXTENSIONS = {
    ".pdf", ".doc", ".docx",
    ".xls", ".xlsx", ".csv",
    ".txt", ".rtf", ".odt",
    ".ods", ".ppt", ".pptx",
    ".zip", ".7z", ".rar",
    ".tar", ".gz", ".bz2",
    ".json", ".xml",
    ".jpg", ".jpeg", ".png",
    ".tif", ".tiff",
    ".mp3", ".wav", ".mp4",
    ".mov", ".m4v", ".webm",
}


# ============================================================
# SOURCES
# ============================================================

# type:
#   official
#   court
#   government
#   archive
#   secondary
#   community
#
# trust:
#   primary
#   institutional
#   secondary
#   community
#
# auto_download=False means that discovery is allowed,
# but automatic downloading is disabled.

# The complete reviewed 2027 registry is embedded so loader.py is standalone.
SOURCE_REGISTRY_JSON = "[{\"name\":\"DOJ Epstein Library\",\"url\":\"https://www.justice.gov/epstein\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":true,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Current DOJ EFTA public library index; page states last updated 2026-12-11.\"},{\"name\":\"DOJ Epstein Disclosures\",\"url\":\"https://www.justice.gov/epstein/doj-disclosures\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":true,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Index for EFTA datasets 1-12, court records, FBI investigative holdings, FOIA and prior disclosures.\"},{\"name\":\"DOJ EFTA Data Set 01\",\"url\":\"https://www.justice.gov/epstein/doj-disclosures/data-set-1-files\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":true,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Dataset index page; crawler should follow pagination and register PDF links as candidates.\"},{\"name\":\"DOJ EFTA Data Set 02\",\"url\":\"https://www.justice.gov/epstein/doj-disclosures/data-set-2-files\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":true,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Dataset index page; crawler should follow pagination and register PDF links as candidates.\"},{\"name\":\"DOJ EFTA Data Set 03\",\"url\":\"https://www.justice.gov/epstein/doj-disclosures/data-set-3-files\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":true,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Dataset index page; crawler should follow pagination and register PDF links as candidates.\"},{\"name\":\"DOJ EFTA Data Set 04\",\"url\":\"https://www.justice.gov/epstein/doj-disclosures/data-set-4-files\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":true,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Dataset index page; crawler should follow pagination and register PDF links as candidates.\"},{\"name\":\"DOJ EFTA Data Set 05\",\"url\":\"https://www.justice.gov/epstein/doj-disclosures/data-set-5-files\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":true,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Dataset index page; crawler should follow pagination and register PDF links as candidates.\"},{\"name\":\"DOJ EFTA Data Set 06\",\"url\":\"https://www.justice.gov/epstein/doj-disclosures/data-set-6-files\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":true,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Dataset index page; crawler should follow pagination and register PDF links as candidates.\"},{\"name\":\"DOJ EFTA Data Set 07\",\"url\":\"https://www.justice.gov/epstein/doj-disclosures/data-set-7-files\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":true,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Dataset index page; crawler should follow pagination and register PDF links as candidates.\"},{\"name\":\"DOJ EFTA Data Set 08\",\"url\":\"https://www.justice.gov/epstein/doj-disclosures/data-set-8-files\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":true,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Dataset index page; crawler should follow pagination and register PDF links as candidates.\"},{\"name\":\"DOJ EFTA Data Set 09\",\"url\":\"https://www.justice.gov/epstein/doj-disclosures/data-set-9-files\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":true,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Dataset index page; crawler should follow pagination and register PDF links as candidates.\"},{\"name\":\"DOJ EFTA Data Set 10\",\"url\":\"https://www.justice.gov/epstein/doj-disclosures/data-set-10-files\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":true,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Dataset index page; crawler should follow pagination and register PDF links as candidates.\"},{\"name\":\"DOJ EFTA Data Set 11\",\"url\":\"https://www.justice.gov/epstein/doj-disclosures/data-set-11-files\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":true,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Dataset index page; crawler should follow pagination and register PDF links as candidates.\"},{\"name\":\"DOJ EFTA Data Set 12\",\"url\":\"https://www.justice.gov/epstein/doj-disclosures/data-set-12-files\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":true,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Dataset index page; crawler should follow pagination and register PDF links as candidates.\"},{\"name\":\"FBI Vault Jeffrey Epstein\",\"url\":\"https://vault.fbi.gov/jeffrey-epstein/\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":true,\"reviewed_on\":\"2027-01-01\",\"notes\":\"FBI Vault collection lists Jeffrey Epstein Parts 01-22.\"},{\"name\":\"FBI Investigative Holdings Review\",\"url\":\"https://vault.fbi.gov/records-regarding-the-review-of-the-investigative-holdings-related-to-jeffrey-epstein/records-regarding-the-review-of-the-investigative-holdings-related-to-jeffrey-epstein\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":true,\"reviewed_on\":\"2027-01-01\",\"notes\":\"FBI Vault index for investigative-holdings review; current crawl shows at least Part 17.\"},{\"name\":\"House Oversight Epstein Staff Report 2026-11-10\",\"url\":\"https://oversight.house.gov/release/house-oversight-committee-releases-report-on-the-federal-governments-mishandling-of-epstein-and-maxwell-criminal-investigations/\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":true,\"reviewed_on\":\"2027-01-01\",\"notes\":\"House Oversight majority staff report, published 2026-11-10.\"},{\"name\":\"House Oversight Gates and Groff Transcripts 2026-06-23\",\"url\":\"https://oversight.house.gov/release/oversight-committee-releases-gates-and-groff-transcripts/\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":true,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Committee release for transcripts of the June 2026 interviews.\"},{\"name\":\"House Oversight Additional Transcripts 2026-06-04\",\"url\":\"https://oversight.house.gov/release/oversight-committee-releases-additional-epstein-investigation-transcripts/\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":true,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Committee release for additional interview transcripts.\"},{\"name\":\"House Oversight DOJ Production 2025\",\"url\":\"https://oversight.house.gov/release/oversight-committee-releases-epstein-records-provided-by-the-department-of-justice/\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":true,\"reviewed_on\":\"2027-01-01\",\"notes\":\"House committee record release from DOJ; 2025 index.\"},{\"name\":\"House Oversight Estate Production 2025\",\"url\":\"https://oversight.house.gov/release/oversight-committee-releases-records-provided-by-the-epstein-estate-chairman-comer-provides-statement/\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":true,\"reviewed_on\":\"2027-01-01\",\"notes\":\"House committee index for records produced by the estate; review file candidates individually.\"},{\"name\":\"DOJ OIP FOIA Library\",\"url\":\"https://www.justice.gov/oip/available-documents-oip\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Broad FOIA release index. Discovery only until individual items are manually scoped.\"},{\"name\":\"DOJ EFTA Publication Press Release 2026-01-30\",\"url\":\"https://www.justice.gov/opa/pr/department-justice-publishes-35-million-responsive-pages-compliance-epstein-files\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Context source: DOJ release states nearly 3.5m pages in aggregate and describes media content; index/metadata only.\"},{\"name\":\"DOJ OIG\",\"url\":\"https://oig.justice.gov/reports\",\"type\":\"government\",\"trust\":\"institutional\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Broad site root; discovery-only until an Epstein-specific page is entered.\"},{\"name\":\"DOJ OIP Documents\",\"url\":\"https://www.justice.gov/oip/available-documents-oip\",\"type\":\"official\",\"trust\":\"primary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Broad FOIA index; do not auto-enable downloads.\"},{\"name\":\"PACER\",\"url\":\"https://pacer.uscourts.gov/\",\"type\":\"court\",\"trust\":\"primary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Authenticated court records service; no unattended downloads.\"},{\"name\":\"CourtListener\",\"url\":\"https://www.courtlistener.com/\",\"type\":\"court\",\"trust\":\"institutional\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Broad docket index; discovery-only pending case-specific seed URLs.\"},{\"name\":\"CourtListener RECAP\",\"url\":\"https://www.courtlistener.com/recap/\",\"type\":\"court\",\"trust\":\"institutional\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Broad docket mirror; discovery-only pending case-specific seed URLs.\"},{\"name\":\"USVI Recorder of Deeds\",\"url\":\"https://usvi.publicsearch.us/\",\"type\":\"government\",\"trust\":\"primary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Search portal; no unattended downloads.\"},{\"name\":\"Florida State Attorney 15th Judicial Circuit\",\"url\":\"https://sa15.org/public-records/\",\"type\":\"government\",\"trust\":\"primary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Broad public-records portal; discovery-only.\"},{\"name\":\"GovInfo\",\"url\":\"https://www.govinfo.gov/\",\"type\":\"government\",\"trust\":\"primary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Broad federal publication index; discovery-only pending a targeted search seed.\"},{\"name\":\"Congress.gov\",\"url\":\"https://www.congress.gov/\",\"type\":\"government\",\"trust\":\"primary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Broad legislative index; discovery-only pending a targeted bill/record seed.\"},{\"name\":\"National Archives\",\"url\":\"https://www.archives.gov/\",\"type\":\"government\",\"trust\":\"primary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Broad archive root; discovery-only pending a targeted catalog search.\"},{\"name\":\"ICE FOIA\",\"url\":\"https://www.ice.gov/foia\",\"type\":\"government\",\"trust\":\"primary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Broad FOIA root; discovery-only.\"},{\"name\":\"State Department FOIA\",\"url\":\"https://foia.state.gov/\",\"type\":\"government\",\"trust\":\"primary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Broad FOIA root; discovery-only.\"},{\"name\":\"Treasury FOIA\",\"url\":\"https://home.treasury.gov/footer/freedom-of-information-act\",\"type\":\"government\",\"trust\":\"primary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Broad FOIA root; discovery-only.\"},{\"name\":\"SEC EDGAR\",\"url\":\"https://www.sec.gov/edgar/search/\",\"type\":\"government\",\"trust\":\"primary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Broad financial filing search; discovery-only until a targeted entity/date query is recorded.\"},{\"name\":\"FEC\",\"url\":\"https://www.fec.gov/data/\",\"type\":\"government\",\"trust\":\"primary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Broad campaign-finance search; discovery-only until targeted.\"},{\"name\":\"ICIJ Offshore Leaks\",\"url\":\"https://offshoreleaks.icij.org/\",\"type\":\"archive\",\"trust\":\"secondary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Secondary data source; metadata only until relevance and terms are reviewed.\"},{\"name\":\"OpenCorporates\",\"url\":\"https://opencorporates.com/\",\"type\":\"archive\",\"trust\":\"secondary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Secondary corporate data source; discovery-only.\"},{\"name\":\"ProPublica Nonprofit Explorer\",\"url\":\"https://projects.propublica.org/nonprofits/\",\"type\":\"archive\",\"trust\":\"secondary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Secondary nonprofit index; discovery-only.\"},{\"name\":\"DocumentCloud\",\"url\":\"https://www.documentcloud.org/\",\"type\":\"archive\",\"trust\":\"secondary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Broad document hosting root; discovery-only.\"},{\"name\":\"MuckRock\",\"url\":\"https://www.muckrock.com/\",\"type\":\"archive\",\"trust\":\"secondary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Broad FOIA portal; discovery-only until a specific record is selected.\"},{\"name\":\"Internet Archive\",\"url\":\"https://archive.org/\",\"type\":\"archive\",\"trust\":\"secondary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Broad archive root; discovery-only. Observe item-specific rights and restrictions.\"},{\"name\":\"Epstein Files GitHub Index\",\"url\":\"https://github.com/yung-megafone/Epstein-Files\",\"type\":\"secondary\",\"trust\":\"secondary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Third-party index; use for references, not bulk mirroring.\"},{\"name\":\"EpsteinScan\",\"url\":\"https://www.epsteinscan.org/\",\"type\":\"secondary\",\"trust\":\"secondary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Third-party search/index; discovery-only.\"},{\"name\":\"Epstein Exposed\",\"url\":\"https://epsteinexposed.com/resources\",\"type\":\"secondary\",\"trust\":\"secondary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Third-party index; discovery-only.\"},{\"name\":\"Epstein Project\",\"url\":\"https://epsteinproject.org/\",\"type\":\"secondary\",\"trust\":\"secondary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Third-party project; discovery-only.\"},{\"name\":\"Epstein Suite\",\"url\":\"https://epsteinsuite.com/\",\"type\":\"secondary\",\"trust\":\"secondary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Third-party project; discovery-only.\"},{\"name\":\"Epstein Graph\",\"url\":\"https://epsteingraph.com/\",\"type\":\"secondary\",\"trust\":\"secondary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Third-party visualization; discovery-only.\"},{\"name\":\"Epstein Observer\",\"url\":\"https://epstein.observer/\",\"type\":\"secondary\",\"trust\":\"secondary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Third-party index; discovery-only.\"},{\"name\":\"Track the Files\",\"url\":\"https://trackthefiles.org/\",\"type\":\"secondary\",\"trust\":\"secondary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Third-party index; discovery-only.\"},{\"name\":\"Epstein Unboxed\",\"url\":\"https://www.epsteinunboxed.com/\",\"type\":\"secondary\",\"trust\":\"secondary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Third-party index; discovery-only.\"},{\"name\":\"Search Epstein Files\",\"url\":\"https://searchepsteinfiles.com/\",\"type\":\"secondary\",\"trust\":\"secondary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Third-party search; discovery-only.\"},{\"name\":\"Epstein Filez\",\"url\":\"https://epsteinfilez.com/\",\"type\":\"secondary\",\"trust\":\"secondary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Third-party archive; discovery-only.\"},{\"name\":\"Epstein Forums\",\"url\":\"https://epsteinforums.org/\",\"type\":\"community\",\"trust\":\"community\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Community reference only; no automated content downloads.\"},{\"name\":\"JEEScholar\",\"url\":\"https://jeescholar.com/\",\"type\":\"secondary\",\"trust\":\"secondary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Secondary source; discovery-only.\"},{\"name\":\"Money Network\",\"url\":\"https://tommycarstensen.com/epstein/money_network.html\",\"type\":\"secondary\",\"trust\":\"secondary\",\"auto_download\":false,\"reviewed_on\":\"2027-01-01\",\"notes\":\"Independent research page; discovery-only.\"}]"
SOURCES = json.loads(SOURCE_REGISTRY_JSON)


# ============================================================
# LOGGING
# ============================================================

def setup_logging(root: Path):
    log_dir = root / "09_LOGS"
    log_dir.mkdir(parents=True, exist_ok=True)

    log_file = log_dir / "archive.log"

    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s | %(levelname)-7s | %(message)s",
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )


def log(level, message):
    getattr(logging, level.lower())(message)


# ============================================================
# TERMINAL UI
# ============================================================

def banner():
    print()
    print("=" * 72)
    print("  EPSTEIN ARCHIVE :: PUBLIC RECORD COLLECTION SYSTEM")
    print("  Version:", VERSION)
    print("=" * 72)
    print()


def pause():
    input("\nPress ENTER to continue...")


def ask_yes_no(question, default=False):
    suffix = "[Y/n]" if default else "[y/N]"

    answer = input(f"{question} {suffix}: ").strip().lower()

    if not answer:
        return default

    return answer in ("y", "yes", "д", "да")


def menu():
    print("\n" + "=" * 56)
    print("EPSTEIN ARCHIVE :: PUBLIC RECORDS")
    print("=" * 56)
    print("  [1] Синхронизация")
    print("  [2] Проверка архива")
    print("  [3] Поиск по файлам или содержимому")
    print("  [0] Выход")
    print("=" * 56)


# ============================================================
# FILESYSTEM LAYOUT
# ============================================================

DIRECTORIES = [
    "00_ADMIN",
    "01_RAW_OFFICIAL",
    "02_MEDIA_ARCHIVES",
    "03_SECONDARY_ARCHIVES",
    "04_COMMUNITY_RESEARCH",
    "05_DERIVED/OCR",
    "05_DERIVED/EXTRACTED_TEXT",
    "05_DERIVED/TRANSCRIPTS",
    "05_DERIVED/METADATA",
    "06_DATABASE",
    "07_MANIFESTS",
    "08_MONITORING",
    "09_LOGS",
    "99_STAGING/DISCOVERED",
    "99_STAGING/DOWNLOADING",
    "99_STAGING/QUARANTINE",
]

CONTROL_DIRECTORIES = {
    "00_ADMIN", "06_DATABASE", "07_MANIFESTS", "08_MONITORING",
    "09_LOGS", "99_STAGING",
}


def initialize_layout(root: Path):
    created = []
    root.mkdir(parents=True, exist_ok=True)
    for item in DIRECTORIES:
        path = root / item
        if not path.exists():
            path.mkdir(parents=True, exist_ok=True)
            created.append(item)
        elif not path.is_dir():
            raise RuntimeError("Expected directory but found a file: {}".format(path))
    return created


def _unescape_mount_field(value):
    return value.replace("\\040", " ").replace("\\011", "\t").replace("\\134", "\\")


def detect_volume(path: Path):
    """Return mount/device/filesystem details for the partition containing path."""
    path = path.resolve()
    if sys.platform.startswith("linux"):
        candidates = []
        try:
            lines = Path("/proc/self/mountinfo").read_text(encoding="utf-8").splitlines()
        except OSError:
            lines = []
        for line in lines:
            if " - " not in line:
                continue
            left, right = line.split(" - ", 1)
            lf = left.split()
            rf = right.split()
            if len(lf) < 6 or len(rf) < 2:
                continue
            mountpoint = Path(_unescape_mount_field(lf[4])).resolve()
            try:
                if os.path.commonpath([str(path), str(mountpoint)]) != str(mountpoint):
                    continue
            except ValueError:
                continue
            candidates.append({
                "mountpoint": mountpoint,
                "device": _unescape_mount_field(rf[1]),
                "filesystem": rf[0],
                "options": set(lf[5].split(",")),
                "mount_options": set(rf[2].split(",")) if len(rf) > 2 else set(),
            })
        if candidates:
            return max(candidates, key=lambda x: len(str(x["mountpoint"])))
    anchor = Path(path.anchor or "/").resolve()
    return {
        "mountpoint": anchor,
        "device": str(anchor),
        "filesystem": "unknown",
        "options": set(),
        "mount_options": set(),
    }


def choose_root():
    volume = detect_volume(SCRIPT_DIR)
    mountpoint = volume["mountpoint"]
    print("\\nPARTITION")
    print("Loader:      ", SCRIPT_DIR)
    print("Mount point: ", mountpoint)
    print("Device:      ", volume["device"])
    print("Filesystem:  ", volume["filesystem"])
    print("Archive:     ", ARCHIVE_ROOT)

    if SCRIPT_DIR != mountpoint:
        raise SystemExit(
            "loader.py must be placed directly in the root of the mounted partition. "
            "Detected partition root: {}".format(mountpoint)
        )
    if "ro" in volume["options"] or "ro" in volume["mount_options"]:
        raise SystemExit("The archive partition is mounted read-only.")
    if str(mountpoint) == "/" and not ask_yes_no(
        "WARNING: loader.py is on the system root filesystem. Continue anyway?", False
    ):
        raise SystemExit("Stopped to protect the system filesystem.")

    try:
        probe = SCRIPT_DIR / ".epstein_write_test"
        with probe.open("xb") as handle:
            handle.write(b"EPSTEIN-ARCHIVE-WRITE-TEST")
        probe.unlink()
    except FileExistsError:
        raise SystemExit("A write-test file already exists; inspect it manually.")
    except OSError as exc:
        raise SystemExit("Partition is not writable: {}".format(exc))

    if ARCHIVE_ROOT.is_symlink():
        raise SystemExit("EPSTEIN must be a real directory, not a symbolic link.")
    return ARCHIVE_ROOT


# ============================================================
# DATABASE
# ============================================================

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    url TEXT NOT NULL,
    source_type TEXT,
    trust_level TEXT,
    auto_download INTEGER DEFAULT 1,
    status INTEGER,
    last_checked TEXT,
    error TEXT
);

CREATE TABLE IF NOT EXISTS candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT UNIQUE NOT NULL,
    source_id INTEGER,
    discovered_from TEXT,
    depth INTEGER DEFAULT 0,
    status INTEGER,
    content_type TEXT,
    expected_size INTEGER,
    filename TEXT,
    last_checked TEXT,
    error TEXT,
    manual_review INTEGER DEFAULT 0,
    excluded_reason TEXT,
    download_enabled INTEGER DEFAULT 1,
    download_approved INTEGER NOT NULL DEFAULT 0,
    recovery_approved INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY(source_id) REFERENCES sources(id)
);

CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    candidate_id INTEGER,
    source_id INTEGER,
    url TEXT,
    path TEXT UNIQUE NOT NULL,
    filename TEXT,
    size INTEGER,
    sha256 TEXT,
    etag TEXT,
    last_modified TEXT,
    downloaded_at TEXT,
    verification_status TEXT,
    duplicate_group TEXT,
    mtime_ns INTEGER,
    inode INTEGER,
    device INTEGER,
    first_seen TEXT,
    FOREIGN KEY(candidate_id) REFERENCES candidates(id)
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT,
    level TEXT,
    event_type TEXT,
    url TEXT,
    message TEXT
);

CREATE TABLE IF NOT EXISTS crawl_pages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT UNIQUE NOT NULL,
    source_id INTEGER,
    status INTEGER,
    crawled_at TEXT,
    error TEXT
);

CREATE TABLE IF NOT EXISTS file_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id INTEGER NOT NULL,
    previous_sha256 TEXT,
    previous_size INTEGER,
    observed_at TEXT NOT NULL,
    reason TEXT,
    FOREIGN KEY(file_id) REFERENCES files(id)
);

CREATE TABLE IF NOT EXISTS archive_state (
    state_key TEXT PRIMARY KEY,
    state_value TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS assistant_decisions (
    action_key TEXT PRIMARY KEY,
    context_hash TEXT NOT NULL,
    decision TEXT NOT NULL,
    decision_at TEXT NOT NULL,
    rationale TEXT
);

CREATE TABLE IF NOT EXISTS assistant_activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at TEXT NOT NULL,
    action_key TEXT NOT NULL,
    recommendation TEXT NOT NULL,
    decision TEXT,
    result TEXT
);

CREATE TABLE IF NOT EXISTS file_text (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id INTEGER NOT NULL UNIQUE,
    path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    extraction_method TEXT NOT NULL,
    extracted_at TEXT NOT NULL,
    character_count INTEGER NOT NULL,
    content TEXT NOT NULL,
    FOREIGN KEY(file_id) REFERENCES files(id)
);

CREATE TABLE IF NOT EXISTS file_text_status (
    file_id INTEGER PRIMARY KEY,
    path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    status TEXT NOT NULL,
    extraction_method TEXT,
    attempted_at TEXT NOT NULL,
    character_count INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    FOREIGN KEY(file_id) REFERENCES files(id)
);

CREATE INDEX IF NOT EXISTS idx_file_text_status_state
ON file_text_status(status, sha256);

CREATE INDEX IF NOT EXISTS idx_candidates_status
ON candidates(status);

CREATE INDEX IF NOT EXISTS idx_files_hash
ON files(sha256);

CREATE INDEX IF NOT EXISTS idx_files_path
ON files(path);

CREATE INDEX IF NOT EXISTS idx_file_versions_file
ON file_versions(file_id);

CREATE INDEX IF NOT EXISTS idx_assistant_activity_time
ON assistant_activity(occurred_at);

CREATE INDEX IF NOT EXISTS idx_file_text_sha
ON file_text(sha256);

CREATE INDEX IF NOT EXISTS idx_events_timestamp
ON events(timestamp);
"""


def backup_database(root: Path, db=None):
    """Create a consistent SQLite backup without copying WAL files manually."""
    backup_dir = root / "00_ADMIN" / "db_backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    destination = backup_dir / "archive_{}.sqlite".format(stamp)
    own_connection = db is None
    source = db or sqlite3.connect(root / "06_DATABASE" / DATABASE_NAME)
    target = sqlite3.connect(destination)
    try:
        source.backup(target)
        target.execute("PRAGMA integrity_check")
        target.commit()
    finally:
        target.close()
        if own_connection:
            source.close()
    return destination


def connect_db(root: Path):
    db_path = root / "06_DATABASE" / DATABASE_NAME
    db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=10000")

    # Back up the existing database before adding the durable content-index
    # checkpoint table or any other schema objects.
    existing_tables = {
        row["name"] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }
    if db_path.exists() and db_path.stat().st_size > 0 and "file_text_status" not in existing_tables:
        backup_database(root, conn)

    conn.executescript(SCHEMA)

    additions = {
        "candidates": {
            "download_approved": "INTEGER NOT NULL DEFAULT 0",
            "recovery_approved": "INTEGER NOT NULL DEFAULT 0",
        },
        "files": {
            "mtime_ns": "INTEGER",
            "inode": "INTEGER",
            "device": "INTEGER",
            "first_seen": "TEXT",
        },
    }
    migration_needed = False
    for table, columns in additions.items():
        existing = {row["name"] for row in conn.execute("PRAGMA table_info({})".format(table))}
        if any(column not in existing for column in columns):
            migration_needed = True

    if migration_needed and db_path.exists() and db_path.stat().st_size > 0:
        backup_database(root, conn)

    for table, columns in additions.items():
        existing = {row["name"] for row in conn.execute("PRAGMA table_info({})".format(table))}
        for column, declaration in columns.items():
            if column not in existing:
                conn.execute("ALTER TABLE {} ADD COLUMN {} {}".format(table, column, declaration))

    # FTS5 is included in most Python SQLite builds. If unavailable, the
    # program retains the plain-text table and falls back to LIKE search.
    try:
        conn.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS file_text_fts "
            "USING fts5(path UNINDEXED, content, tokenize='unicode61')"
        )
        fts_count = conn.execute("SELECT COUNT(*) FROM file_text_fts").fetchone()[0]
        text_count = conn.execute("SELECT COUNT(*) FROM file_text").fetchone()[0]
        if fts_count != text_count:
            # Rebuild FTS from the durable text table. This repairs older databases
            # where file_text existed but the FTS virtual table was empty/incomplete.
            conn.execute("DELETE FROM file_text_fts")
            conn.execute(
                "INSERT INTO file_text_fts(path,content) "
                "SELECT path,content FROM file_text ORDER BY id"
            )
        conn.execute("INSERT INTO archive_state(state_key,state_value,updated_at) "
                     "VALUES('fts5_available','1',?) "
                     "ON CONFLICT(state_key) DO UPDATE SET state_value='1',updated_at=excluded.updated_at",
                     (utc_now(),))
    except sqlite3.OperationalError:
        conn.execute(
            "INSERT INTO archive_state(state_key,state_value,updated_at) "
            "VALUES('fts5_available','0',?) "
            "ON CONFLICT(state_key) DO UPDATE SET state_value='0',updated_at=excluded.updated_at",
            (utc_now(),)
        )

    # Adopt legacy text rows as completed checkpoints. This prevents a loader
    # upgrade from re-extracting every document that was already indexed.
    conn.execute(
        """INSERT OR IGNORE INTO file_text_status
           (file_id,path,sha256,status,extraction_method,attempted_at,character_count,error)
           SELECT file_id,path,sha256,'INDEXED',extraction_method,extracted_at,
                  character_count,NULL
           FROM file_text"""
    )
    conn.commit()
    return conn


def get_archive_state(db, key, default=None):
    row = db.execute(
        "SELECT state_value FROM archive_state WHERE state_key=?", (key,)
    ).fetchone()
    return row["state_value"] if row else default


def set_archive_state(db, key, value):
    db.execute(
        """INSERT INTO archive_state(state_key,state_value,updated_at)
           VALUES(?,?,?)
           ON CONFLICT(state_key) DO UPDATE SET
             state_value=excluded.state_value, updated_at=excluded.updated_at""",
        (key, str(value), utc_now()),
    )
    db.commit()


def assistant_prompt(db, action_key, context, recommendation, question):
    """Ask once per materially unchanged context; record approval or refusal."""
    context_json = json.dumps(context, ensure_ascii=False, sort_keys=True)
    context_hash = hashlib.sha256(context_json.encode("utf-8")).hexdigest()
    previous = db.execute(
        "SELECT context_hash, decision FROM assistant_decisions WHERE action_key=?",
        (action_key,),
    ).fetchone()

    if previous and previous["context_hash"] == context_hash:
        if previous["decision"] == "declined":
            print("Ранее отклонено: {}".format(recommendation))
            return False
        if previous["decision"] == "approved":
            return True

    print("\\nРЕКОМЕНДАЦИЯ")
    print(recommendation)
    answer = ask_yes_no(question, False)
    decision = "approved" if answer else "declined"

    db.execute(
        """INSERT INTO assistant_decisions(action_key,context_hash,decision,decision_at,rationale)
           VALUES(?,?,?,?,?)
           ON CONFLICT(action_key) DO UPDATE SET
             context_hash=excluded.context_hash,
             decision=excluded.decision,
             decision_at=excluded.decision_at,
             rationale=excluded.rationale""",
        (action_key, context_hash, decision, utc_now(), recommendation),
    )
    db.execute(
        """INSERT INTO assistant_activity(occurred_at,action_key,recommendation,decision,result)
           VALUES(?,?,?,?,?)""",
        (utc_now(), action_key, recommendation, decision, "approved" if answer else "declined"),
    )
    db.commit()
    return answer


def record_assistant_activity(db, action_key, recommendation, result):
    db.execute(
        """INSERT INTO assistant_activity(occurred_at,action_key,recommendation,decision,result)
           VALUES(?,?,?,?,?)""",
        (utc_now(), action_key, recommendation, "automatic", str(result)),
    )
    db.commit()


def event(db, level, event_type, message, url=None):
    db.execute(
        """
        INSERT INTO events
        (timestamp, level, event_type, url, message)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            utc_now(),
            level,
            event_type,
            url,
            message,
        ),
    )
    db.commit()


def utc_now():
    return datetime.now(timezone.utc).isoformat()


# ============================================================
# SOURCE REGISTRY
# ============================================================

def load_external_sources():
    """Return the reviewed source registry embedded in this one-file program."""
    return list(SOURCES)


def register_sources(db):
    for source in load_external_sources():
        db.execute(
            """
            INSERT INTO sources
            (name, url, source_type, trust_level, auto_download)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET
                url=excluded.url,
                source_type=excluded.source_type,
                trust_level=excluded.trust_level,
                auto_download=excluded.auto_download
            """,
            (
                source["name"],
                source["url"],
                source["type"],
                source["trust"],
                int(source.get("auto_download", True)),
            ),
        )

    db.commit()


def get_source_id(db, name):
    row = db.execute(
        "SELECT id FROM sources WHERE name=?",
        (name,),
    ).fetchone()

    return row["id"] if row else None


# ============================================================
# HTTP
# ============================================================

def make_request(url, method="GET", headers=None):
    request_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "*/*",
    }

    if headers:
        request_headers.update(headers)

    req = urllib.request.Request(
        url,
        headers=request_headers,
        method=method,
    )

    return urllib.request.urlopen(
        req,
        timeout=REQUEST_TIMEOUT,
    )


def probe_url(url):
    """
    Return:
        status, content_type, content_length, final_url, error
    """

    try:
        response = make_request(url, "HEAD")

        status = response.getcode()
        headers = response.headers
        final_url = response.geturl()

        content_type = headers.get("Content-Type")
        content_length = headers.get("Content-Length")

        size = None

        if content_length and content_length.isdigit():
            size = int(content_length)

        response.close()

        return status, content_type, size, final_url, None

    except urllib.error.HTTPError as exc:
        status = exc.code

        if status not in (405, 501):
            return status, None, None, url, str(exc)

    except Exception as exc:
        log("debug", f"HEAD failed: {url}: {exc}")

    # Fallback to Range GET.

    try:
        response = make_request(
            url,
            "GET",
            {"Range": "bytes=0-0"},
        )

        status = response.getcode()
        headers = response.headers

        content_type = headers.get("Content-Type")
        content_length = headers.get("Content-Length")

        size = None

        content_range = headers.get("Content-Range")

        if content_range:
            match = re.search(r"/(\d+)$", content_range)

            if match:
                size = int(match.group(1))

        elif content_length and content_length.isdigit():
            size = int(content_length)

        final_url = response.geturl()

        response.close()

        return status, content_type, size, final_url, None

    except urllib.error.HTTPError as exc:
        return exc.code, None, None, url, str(exc)

    except Exception as exc:
        return None, None, None, url, str(exc)


def is_success(status):
    return status is not None and 200 <= status < 400


# ============================================================
# SOURCE AVAILABILITY CHECK
# ============================================================

def probe_sources(db):
    print("\n[PHASE 1] SOURCE AVAILABILITY CHECK\n")

    rows = db.execute(
        "SELECT * FROM sources ORDER BY id"
    ).fetchall()

    for row in rows:
        url = row["url"]

        log("info", f"Checking source: {row['name']}")

        status, ctype, size, final_url, error = probe_url(url)

        db.execute(
            """
            UPDATE sources
            SET status=?, last_checked=?, error=?
            WHERE id=?
            """,
            (
                status,
                utc_now(),
                error,
                row["id"],
            ),
        )

        if is_success(status):
            log("info", f"AVAILABLE [{status}] {row['name']}")
        else:
            log(
                "warning",
                f"UNAVAILABLE [{status}] {row['name']} :: {error}",
            )

        event(
            db,
            "INFO" if is_success(status) else "WARN",
            "SOURCE_PROBE",
            f"HTTP {status}; {error or 'OK'}",
            url,
        )

        db.commit()
        time.sleep(CRAWL_DELAY)


# ============================================================
# HTML LINK EXTRACTION
# ============================================================

class LinkParser(HTMLParser):

    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)

        for key in ("href", "src", "data-href"):
            value = attrs.get(key)

            if value:
                self.links.append(value)


def extract_links(html, base_url):
    parser = LinkParser()

    try:
        parser.feed(html)
    except Exception:
        pass

    result = []

    for link in parser.links:
        absolute = urljoin(base_url, link)
        absolute, _ = urldefrag(absolute)

        parsed = urlparse(absolute)

        if parsed.scheme not in ("http", "https"):
            continue

        result.append(absolute)

    return list(dict.fromkeys(result))


# ============================================================
# URL CLASSIFICATION
# ============================================================

def is_manual_review_url(url):
    text = unquote(url).lower()

    for pattern in MANUAL_REVIEW_PATTERNS:
        if re.search(pattern, text, re.I):
            return True

    return False


def extension_of(url):
    path = unquote(urlparse(url).path)
    return Path(path).suffix.lower()


def looks_like_document(url, content_type=None):
    ext = extension_of(url)

    if ext in IGNORE_EXTENSIONS:
        return False

    if ext in DOCUMENT_EXTENSIONS:
        return True

    if content_type:
        ctype = content_type.lower()

        if any(x in ctype for x in (
            "pdf",
            "msword",
            "officedocument",
            "spreadsheet",
            "presentation",
            "octet-stream",
            "text/plain",
            "text/csv",
            "image/",
            "video/",
            "audio/",
            "application/zip",
        )):
            return True

    return False


def is_safe_document_candidate(row):
    """Only permit review/download of text-oriented document formats."""
    url = row["url"]
    filename = row["filename"] or filename_from_url(url)
    ext = extension_of(url) or Path(filename).suffix.lower()
    content_type = (row["content_type"] or "").split(";", 1)[0].strip().lower()

    if content_type.startswith(("image/", "audio/", "video/")):
        return False
    if content_type in ("text/html", "application/xhtml+xml", "text/javascript", "application/javascript"):
        return False
    if "zip" in content_type:
        return False

    # Some agencies serve legitimate PDFs/Office files as octet-stream.
    # A known safe extension is sufficient; unknown binary payloads remain blocked.
    if ext:
        return ext in SAFE_DOCUMENT_EXTENSIONS
    if "octet-stream" in content_type:
        return False
    return content_type in SAFE_DOCUMENT_CONTENT_TYPES


def filename_from_url(url):
    name = Path(unquote(urlparse(url).path)).name

    if not name:
        name = "download"

    name = re.sub(r"[^A-Za-z0-9._() -]", "_", name)

    return name[:180]


def safe_filename(name):
    name = unquote(name or "download")

    name = name.replace("/", "_")
    name = name.replace("\\", "_")

    name = re.sub(r"[^A-Za-z0-9._() -]", "_", name)

    return name[:180] or "download"


def candidate_directory(source_type):
    mapping = {
        "official": "01_RAW_OFFICIAL",
        "court": "01_RAW_OFFICIAL/FEDERAL_COURTS",
        "government": "01_RAW_OFFICIAL/FOIA_EXTERNAL",
        "archive": "03_SECONDARY_ARCHIVES",
        "secondary": "03_SECONDARY_ARCHIVES",
        "community": "04_COMMUNITY_RESEARCH",
    }

    return mapping.get(source_type, "99_STAGING/DISCOVERED")


# ============================================================
# CANDIDATE REGISTRATION
# ============================================================

def add_candidate(
    db,
    url,
    source_id,
    discovered_from,
    depth,
    download_enabled=True,
):
    if not url.startswith(("http://", "https://")):
        return

    manual = is_manual_review_url(url)

    if manual:
        download_enabled = False

    db.execute(
        """
        INSERT INTO candidates
        (
            url,
            source_id,
            discovered_from,
            depth,
            manual_review,
            download_enabled,
            excluded_reason
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(url) DO UPDATE SET
            discovered_from=COALESCE(
                candidates.discovered_from,
                excluded.discovered_from
            )
        """,
        (
            url,
            source_id,
            discovered_from,
            depth,
            int(manual),
            int(download_enabled),
            "Potentially sensitive URL; manual review required"
            if manual else None,
        ),
    )

    db.commit()


# ============================================================
# CRAWLER
# ============================================================

def fetch_html(url):
    try:
        response = make_request(url, "GET")

        status = response.getcode()
        content_type = response.headers.get("Content-Type", "")

        if "html" not in content_type.lower():
            response.close()
            return status, None, content_type, response.geturl()

        data = response.read(HTML_READ_LIMIT + 1)
        response.close()

        if len(data) > HTML_READ_LIMIT:
            data = data[:HTML_READ_LIMIT]

        encoding = "utf-8"

        charset_match = re.search(
            r"charset=([A-Za-z0-9_-]+)",
            content_type,
            re.I,
        )

        if charset_match:
            encoding = charset_match.group(1)

        try:
            html = data.decode(encoding, errors="replace")
        except LookupError:
            html = data.decode("utf-8", errors="replace")

        return status, html, content_type, response.geturl()

    except urllib.error.HTTPError as exc:
        return exc.code, None, None, url

    except Exception as exc:
        log("warning", f"HTML fetch failed: {url}: {exc}")
        return None, None, None, url


def crawl_source(db, source, source_id):
    print(f"\n[CRAWL] {source['name']}")

    start_url = source["url"]

    queue = [(start_url, 0)]
    visited = set()

    allowed_hosts = {
        urlparse(start_url).netloc.lower()
    }

    page_count = 0

    while queue and page_count < CRAWL_PAGE_LIMIT:

        url, depth = queue.pop(0)

        if url in visited:
            continue

        visited.add(url)

        if depth > CRAWL_DEPTH:
            continue

        page_count += 1

        log("debug", f"CRAWL {depth}: {url}")

        status, html, ctype, final_url = fetch_html(url)

        db.execute(
            """
            INSERT INTO crawl_pages
            (url, source_id, status, crawled_at, error)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(url) DO UPDATE SET
                status=excluded.status,
                crawled_at=excluded.crawled_at,
                error=excluded.error
            """,
            (
                url,
                source_id,
                status,
                utc_now(),
                None if html is not None else "Page unavailable or non-HTML",
            ),
        )

        db.commit()

        if not html:
            continue

        links = extract_links(html, final_url)

        for link in links:

            parsed = urlparse(link)
            host = parsed.netloc.lower()

            ext = extension_of(link)

            if ext in IGNORE_EXTENSIONS:
                continue

            manual = is_manual_review_url(link)

            if looks_like_document(link):
                add_candidate(
                    db,
                    link,
                    source_id,
                    url,
                    depth + 1,
                    source.get("auto_download", True) and not manual,
                )

            # Follow same-host links.
            # Known document-storage hosts are allowed as external
            # discoveries, but are not recursively crawled.

            # Document URLs are candidates, not HTML pages; don't waste crawl budget on them.
            if host in allowed_hosts and depth < CRAWL_DEPTH and not looks_like_document(link):
                if link not in visited:
                    queue.append((link, depth + 1))

        time.sleep(CRAWL_DELAY)

    log(
        "info",
        f"Finished {source['name']}: {page_count} pages visited",
    )


def discover_all(db):
    print("\n[PHASE 2] DEEP DISCOVERY\n")

    sources = db.execute(
        "SELECT * FROM sources ORDER BY id"
    ).fetchall()

    for row in sources:
        source = {
            "name": row["name"],
            "url": row["url"],
            "auto_download": bool(row["auto_download"]),
        }

        try:
            crawl_source(
                db,
                source,
                row["id"],
            )

        except KeyboardInterrupt:
            raise

        except Exception as exc:
            log(
                "error",
                f"Source crawler failed: {row['name']}: {exc}",
            )

            event(
                db,
                "ERROR",
                "CRAWLER_FAILURE",
                str(exc),
                row["url"],
            )


# ============================================================
# CANDIDATE PREFLIGHT
# ============================================================

def probe_candidates(db):
    print("\n[PHASE 3] INDIVIDUAL URL PREFLIGHT\n")

    rows = db.execute(
        """
        SELECT *
        FROM candidates
        ORDER BY id
        """
    ).fetchall()

    total = len(rows)

    print("Candidates:", total)

    for index, row in enumerate(rows, 1):

        url = row["url"]

        log(
            "info",
            f"[{index}/{total}] Checking {url}",
        )

        status, ctype, size, final_url, error = probe_url(url)

        db.execute(
            """
            UPDATE candidates
            SET status=?,
                content_type=?,
                expected_size=?,
                last_checked=?,
                error=?
            WHERE id=?
            """,
            (
                status,
                ctype,
                size,
                utc_now(),
                error,
                row["id"],
            ),
        )

        db.commit()

        if is_success(status):
            log(
                "info",
                f"AVAILABLE [{status}] size={size} type={ctype}",
            )
        else:
            log(
                "warning",
                f"FAILED [{status}] {error or ''}",
            )

        event(
            db,
            "INFO" if is_success(status) else "WARN",
            "CANDIDATE_PREFLIGHT",
            f"HTTP={status}; size={size}; type={ctype}; error={error}",
            url,
        )

        time.sleep(CRAWL_DELAY)

    failed = db.execute(
        """
        SELECT *
        FROM candidates
        WHERE status IS NULL OR status < 200 OR status >= 400
        ORDER BY status, url
        """
    ).fetchall()

    print("\nFAILED / UNAVAILABLE URLS:", len(failed))

    for row in failed:
        print(
            f"  [{row['status']}] {row['url']}"
        )

    if failed and ask_yes_no(
        "Retry failed URL checks now?",
        False,
    ):
        retry_candidate_probes(db, failed)


def retry_candidate_probes(db, rows):
    print("\n[RETRY] Failed URL checks\n")

    for row in rows:

        status = None
        ctype = None
        size = None
        error = None

        for attempt in range(1, RETRY_ATTEMPTS + 1):

            log(
                "info",
                f"Retry {attempt}/{RETRY_ATTEMPTS}: {row['url']}",
            )

            status, ctype, size, final_url, error = probe_url(
                row["url"]
            )

            if is_success(status):
                break

            time.sleep(RETRY_DELAY * attempt)

        db.execute(
            """
            UPDATE candidates
            SET status=?,
                content_type=?,
                expected_size=?,
                last_checked=?,
                error=?
            WHERE id=?
            """,
            (
                status,
                ctype,
                size,
                utc_now(),
                error,
                row["id"],
            ),
        )

        db.commit()


# ============================================================
# DISK CHECKS
# ============================================================

def disk_status(root: Path):
    """Report the whole partition, not just the EPSTEIN subdirectory."""
    usage = shutil.disk_usage(SCRIPT_DIR)
    volume = detect_volume(SCRIPT_DIR)
    archive_size = 0
    for path in iter_archive_files(root):
        try:
            archive_size += path.stat().st_size
        except OSError:
            pass

    print("\nDISK STATUS")
    print("-" * 64)
    print("Mount point:       ", volume["mountpoint"])
    print("Device:            ", volume["device"])
    print("Filesystem:        ", volume["filesystem"])
    print("Total capacity:    ", format_bytes(usage.total))
    print("Used on partition: ", format_bytes(usage.used))
    print("Free:              ", format_bytes(usage.free))
    print("EPSTEIN data:      ", format_bytes(archive_size))
    print("Free after reserve:", format_bytes(max(0, usage.free - MIN_FREE_SPACE_BYTES)))
    return usage


def acquire_lock(root: Path):
    """Prevent two loader processes from modifying one archive concurrently."""
    lock_path = root / "00_ADMIN" / "loader.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)

    def pid_is_alive(pid):
        if pid <= 0:
            return False
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return False

    if lock_path.exists():
        try:
            previous = json.loads(lock_path.read_text(encoding="utf-8"))
            old_pid = int(previous.get("pid", -1))
        except Exception:
            old_pid = -1
        if pid_is_alive(old_pid):
            raise SystemExit("Another loader instance is active (PID {}).".format(old_pid))
        lock_path.unlink(missing_ok=True)
        print("Removed stale loader lock from a previous interrupted session.")

    payload = {
        "pid": os.getpid(),
        "started_at": utc_now(),
        "script": str(Path(__file__).resolve()),
    }
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
    except FileExistsError:
        raise SystemExit("Another loader process acquired the lock.")
    return lock_path


def release_lock(lock_path: Path):
    try:
        payload = json.loads(lock_path.read_text(encoding="utf-8"))
        if int(payload.get("pid", -1)) == os.getpid():
            lock_path.unlink(missing_ok=True)
    except Exception:
        pass


def database_health(db):
    try:
        result = db.execute("PRAGMA integrity_check").fetchone()[0]
        print("SQLite integrity:", result)
        return result == "ok"
    except sqlite3.DatabaseError as exc:
        print("SQLite integrity check failed:", exc)
        return False


def startup_assistant(root: Path, db):
    """Perform safe preparation, explain recommendations, and ask before costly work."""
    print("\n" + "=" * 68)
    print("AUTOMATIC STARTUP REVIEW")
    print("=" * 68)

    disk_status(root)
    print("\nSMART health (read-only):")
    check_smart()

    created = initialize_layout(root)
    if created:
        print("Created missing archive folders:", ", ".join(created))
        record_assistant_activity(
            db, "create_missing_directories",
            "Create required EPSTEIN archive directories",
            "created: {}".format(", ".join(created)),
        )
    else:
        print("Archive directory structure: OK")

    if not database_health(db):
        raise SystemExit(
            "Database integrity is not OK. No repair or download was attempted. "
            "Restore a verified backup or inspect the database first."
        )

    register_sources(db)
    preview = archive_preview(root)
    print("\nExisting archive:")
    print("Files:           ", preview["files"])
    print("Data size:       ", format_bytes(preview["bytes"]))
    print("Unreadable paths:", preview["unreadable"])

    first_inventory = get_archive_state(db, "initial_inventory_done") != "1"
    if first_inventory:
        if preview["files"] == 0:
            result = inventory(root, db, force_hash=True)
            set_archive_state(db, "initial_inventory_done", "1")
            set_archive_state(db, "last_full_hash_at", utc_now())
            record_assistant_activity(
                db, "initial_inventory",
                "Initialize the local archive index",
                "completed automatically: empty archive; {}".format(result),
            )
        else:
            context = {
                "files": preview["files"],
                "bytes": preview["bytes"],
                "newest_mtime_ns": preview["newest_mtime_ns"],
            }
            approved = assistant_prompt(
                db,
                "initial_inventory",
                context,
                "Обнаружены файлы, но первичная инвентаризация ещё не выполнена. "
                "Нужно прочитать файлы, вычислить SHA-256 и внести их в SQLite. "
                "Объём чтения: {}.".format(format_bytes(preview["bytes"])),
                "Выполнить первичную инвентаризацию сейчас?",
            )
            if approved:
                result = inventory(root, db, force_hash=True)
                set_archive_state(db, "initial_inventory_done", "1")
                set_archive_state(db, "last_full_hash_at", utc_now())
                record_assistant_activity(
                    db, "initial_inventory",
                    "Initialize the local archive index",
                    "completed: {}".format(result),
                )
    else:
        result = inventory(root, db, force_hash=False)
        if result["new"] or result["changed"] or result["missing"] or result["errors"]:
            print("\nIncremental inventory detected changes:")
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print("Incremental inventory: no changes detected.")

    last_full = get_archive_state(db, "last_full_hash_at")
    files_now = db.execute(
        "SELECT COUNT(*) FROM files WHERE verification_status!='MISSING'"
    ).fetchone()[0]
    if files_now:
        due = True
        if last_full:
            try:
                due = (datetime.now(timezone.utc) - datetime.fromisoformat(last_full)).days >= 30
            except ValueError:
                due = True
        if due:
            context = {"files": files_now, "last_full_hash_at": last_full}
            if assistant_prompt(
                db,
                "periodic_deep_hash",
                context,
                "Полная проверка SHA-256 не выполнялась 30 дней или ещё ни разу. "
                "Она перечитает {} файлов, но не будет их изменять.".format(files_now),
                "Запустить глубокую проверку целостности?",
            ):
                verify_inventory(root, db)

    last_sources = get_archive_state(db, "last_source_discovery_at")
    source_due = True
    if last_sources:
        try:
            source_due = (datetime.now(timezone.utc) - datetime.fromisoformat(last_sources)).days >= 7
        except ValueError:
            source_due = True
    if source_due:
        context = {
            "source_count": db.execute("SELECT COUNT(*) FROM sources").fetchone()[0],
            "last_source_discovery_at": last_sources,
        }
        if assistant_prompt(
            db,
            "refresh_source_index",
            context,
            "Индекс источников ещё не обновлялся или ему больше семи дней. "
            "Можно проверить доступность источников и найти новые ссылки. "
            "Загрузка документов автоматически не начнётся.",
            "Выполнить переиндексацию публичных источников сейчас?",
        ):
            probe_sources(db)
            discover_all(db)
            probe_candidates(db)
            set_archive_state(db, "last_source_discovery_at", utc_now())
            export_manifests(root, db)
            record_assistant_activity(
                db, "refresh_source_index",
                "Refresh public source indexes",
                "source discovery and preflight completed",
            )

    staging = root / "99_STAGING" / "DOWNLOADING"
    partials = list(staging.glob("*.part")) if staging.exists() else []
    if partials:
        print("\nInterrupted download fragments:", len(partials))
        print("They are preserved; approved downloads can resume from Synchronization.")

    pending = db.execute(
        """SELECT COUNT(*) FROM candidates
           WHERE status>=200 AND status<400 AND download_enabled=1
             AND download_approved=0 AND manual_review=0"""
    ).fetchone()[0]
    print("\nPending document approvals:", pending)
    print("Startup review finished. No unapproved document has been downloaded.")


def format_bytes(value):
    if value is None:
        return "UNKNOWN"

    units = ["B", "KB", "MB", "GB", "TB", "PB"]

    value = float(value)

    for unit in units:
        if value < 1024:
            return f"{value:.2f} {unit}"

        value /= 1024

    return f"{value:.2f} EB"


def check_smart():
    print("\nSMART CHECK")

    executable = shutil.which("smartctl")

    if not executable:
        print("smartctl not installed; SMART check skipped.")
        return

    try:
        scan = subprocess.run(
            [executable, "--scan"],
            capture_output=True,
            text=True,
            timeout=20,
        )

        devices = []

        for line in scan.stdout.splitlines():
            match = re.match(r"^(/dev/\S+)", line)

            if match:
                devices.append(match.group(1))

        if not devices:
            print("No SMART devices detected.")
            return

        for device in devices:
            print("\nDevice:", device)

            result = subprocess.run(
                [
                    executable,
                    "-H",
                    device,
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )

            print(result.stdout or result.stderr)

    except Exception as exc:
        log("warning", f"SMART check failed: {exc}")


# ============================================================
# DOWNLOAD ESTIMATION
# ============================================================

def plan_downloads(db, root=ARCHIVE_ROOT):
    """Subtract already-present documents from the approved download plan."""
    new_rows = []
    repair_rows = []
    already_present = 0
    conflicts = 0
    unknown_size = 0
    known_bytes = 0

    for candidate in candidates_for_download(db):
        existing = db.execute(
            """SELECT * FROM files WHERE url=?
               ORDER BY id DESC LIMIT 1""",
            (candidate["url"],),
        ).fetchone()

        if existing:
            local_path = root / existing["path"]
            if local_path.exists() and existing["verification_status"] != "MISSING":
                if existing["verification_status"] == "CHANGED":
                    if candidate["recovery_approved"]:
                        repair_rows.append(candidate)
                    else:
                        conflicts += 1
                    continue
                if candidate["expected_size"] is None or existing["size"] == candidate["expected_size"]:
                    already_present += 1
                    continue
                # A remote size difference is a possible new version. Require an
                # explicit recovery approval before downloading it as a separate copy.
                if candidate["recovery_approved"]:
                    repair_rows.append(candidate)
                else:
                    conflicts += 1
            else:
                if candidate["recovery_approved"]:
                    repair_rows.append(candidate)
                else:
                    conflicts += 1
                    continue
        else:
            new_rows.append(candidate)

        if candidate["expected_size"] is None:
            unknown_size += 1
        else:
            known_bytes += candidate["expected_size"]

    return {
        "rows": new_rows + repair_rows,
        "new": len(new_rows),
        "repair_or_update": len(repair_rows),
        "already_present": already_present,
        "conflicts": conflicts,
        "unknown_size": unknown_size,
        "known_bytes": known_bytes,
    }


def estimate_download(db, root=ARCHIVE_ROOT):
    plan = plan_downloads(db, root)
    print("\nDOWNLOAD PLAN")
    print("-" * 56)
    print("New documents:          ", plan["new"])
    print("Missing/update candidates:", plan["repair_or_update"])
    print("Already present:        ", plan["already_present"])
    print("Local changed/conflicts:", plan["conflicts"])
    print("Unknown sizes:          ", plan["unknown_size"])
    print("Required known bytes:   ", format_bytes(plan["known_bytes"]))
    return plan["known_bytes"], plan["unknown_size"]


def candidates_for_download(db):
    return db.execute(
        """
        SELECT c.*, s.name AS source_name,
               s.source_type AS source_type,
               s.trust_level AS trust_level,
               s.auto_download AS source_enabled
        FROM candidates c
        LEFT JOIN sources s ON s.id=c.source_id
        WHERE c.status >= 200
          AND c.status < 400
          AND c.download_enabled=1
          AND c.download_approved=1
          AND s.auto_download=1
          AND c.manual_review=0
          AND c.excluded_reason IS NULL
        ORDER BY
            CASE s.trust_level
                WHEN 'primary' THEN 1
                WHEN 'institutional' THEN 2
                WHEN 'secondary' THEN 3
                ELSE 4
            END,
            c.id
        """
    ).fetchall()


def review_download_approvals(db):
    """Approve safe document candidates individually or as reviewed source batches."""
    total_approved = 0
    while True:
        rows = db.execute(
            """
            SELECT c.*, s.name AS source_name
            FROM candidates c
            JOIN sources s ON s.id=c.source_id
            WHERE c.status >= 200 AND c.status < 400
              AND c.manual_review=0 AND c.excluded_reason IS NULL
              AND s.auto_download=1
              AND c.download_approved=0
            ORDER BY s.id, c.id
            """
        ).fetchall()

        grouped = {}
        for row in rows:
            if is_safe_document_candidate(row):
                grouped.setdefault(row["source_id"], []).append(row)

        print("\nDOWNLOAD APPROVAL REVIEW")
        print("-" * 64)
        if not grouped:
            print("No eligible, unapproved document candidates remain.")
            return total_approved

        for source_id, items in grouped.items():
            size = sum(item["expected_size"] or 0 for item in items)
            unknown = sum(1 for item in items if item["expected_size"] is None)
            print(
                "[{}] {} | {} files | known {} | unknown sizes {}".format(
                    source_id, items[0]["source_name"], len(items),
                    format_bytes(size), unknown
                )
            )

        raw = input("\nEnter source ID to inspect (0 = finish): ").strip()
        if not raw.isdigit() or int(raw) == 0:
            return total_approved

        source_id = int(raw)
        selected = grouped.get(source_id, [])
        if not selected:
            print("No eligible documents for that source ID.")
            continue

        known_size = sum(item["expected_size"] or 0 for item in selected)
        unknown = sum(1 for item in selected if item["expected_size"] is None)
        print("\nSource: {}".format(selected[0]["source_name"]))
        print("Eligible files:", len(selected))
        print("Known total: {}; unknown sizes: {}".format(format_bytes(known_size), unknown))
        print("Only PDF/office/text data formats are eligible. Images, audio, video and archives are excluded.")

        for item in selected:
            print(
                "  ID={:<6} {:<42} {:>12}  {}".format(
                    item["id"],
                    (item["filename"] or filename_from_url(item["url"]))[:42],
                    format_bytes(item["expected_size"]),
                    item["url"],
                )
            )

        mode = input(
            "\nApproval mode: [i]ndividual IDs, [a]ll files from this source, [0] skip: "
        ).strip().lower()
        if mode in ("0", "q", "quit", ""):
            continue

        if mode == "i":
            raw_ids = input("Enter candidate IDs separated by commas: ").strip()
            try:
                requested = {int(value.strip()) for value in raw_ids.split(",") if value.strip()}
            except ValueError:
                print("Invalid candidate ID list.")
                continue
            approved = [item for item in selected if item["id"] in requested]
            if not approved or len(approved) != len(requested):
                print("No matching candidates or some IDs do not belong to this source. Nothing approved.")
                continue
        elif mode == "a":
            if not ask_yes_no("Approve ALL listed documents from this source?", False):
                continue
            approved = selected
        else:
            print("Unknown approval mode.")
            continue

        db.executemany(
            "UPDATE candidates SET download_enabled=1, download_approved=1 WHERE id=?",
            [(item["id"],) for item in approved],
        )
        db.commit()
        event(
            db, "INFO", "DOWNLOAD_APPROVAL",
            "Approved {} document candidates from source_id={} (mode={})".format(
                len(approved), source_id, mode
            ),
        )
        total_approved += len(approved)
        print("Approved {} files. Review another source or enter 0 to finish.".format(len(approved)))


# ============================================================
# HASHING AND LOCAL INVENTORY
# ============================================================

def sha256_file(path: Path):
    digest = hashlib.sha256()

    with path.open("rb") as handle:
        while True:
            block = handle.read(CHUNK_SIZE)

            if not block:
                break

            digest.update(block)

    return digest.hexdigest()


def iter_archive_files(root: Path):
    """Walk archive content only; never index program databases, reports or staging."""
    for current, directories, filenames in os.walk(str(root), followlinks=False):
        current_path = Path(current)
        relative_parts = current_path.relative_to(root).parts
        if relative_parts and relative_parts[0] in CONTROL_DIRECTORIES:
            directories[:] = []
            continue
        directories[:] = [
            name for name in directories
            if name not in CONTROL_DIRECTORIES
            and not (current_path / name).is_symlink()
        ]
        for filename in filenames:
            path = current_path / filename
            if filename.endswith(".part") or path.is_symlink():
                continue
            if not path.is_file():
                continue
            yield path


def archive_preview(root: Path):
    """Fast metadata-only scan for a startup estimate; does not read file contents."""
    count = 0
    total_bytes = 0
    newest_mtime = 0
    unreadable = 0
    for path in iter_archive_files(root):
        try:
            info = path.stat()
            count += 1
            total_bytes += info.st_size
            newest_mtime = max(newest_mtime, info.st_mtime_ns)
        except OSError:
            unreadable += 1
    return {
        "files": count,
        "bytes": total_bytes,
        "newest_mtime_ns": newest_mtime,
        "unreadable": unreadable,
    }


def inventory(root: Path, db, force_hash=False):
    """Incrementally reconcile disk content with SQLite and hash only changed/new files."""
    print("\\n[INVENTORY] EPSTEIN content scan")
    known_rows = db.execute(
        "SELECT id,path,size,sha256,mtime_ns,inode,device,verification_status FROM files"
    ).fetchall()
    known = {row["path"]: row for row in known_rows}
    seen = set()
    counters = {
        "seen": 0, "new": 0, "changed": 0, "verified": 0,
        "metadata_only": 0, "hashed": 0, "errors": 0, "missing": 0,
    }

    for path in iter_archive_files(root):
        try:
            relative = str(path.relative_to(root))
            stat = path.stat()
            seen.add(relative)
            counters["seen"] += 1
            previous = known.get(relative)

            same_signature = (
                previous is not None
                and previous["size"] == stat.st_size
                and previous["mtime_ns"] == stat.st_mtime_ns
                and previous["inode"] == getattr(stat, "st_ino", None)
                and previous["device"] == getattr(stat, "st_dev", None)
            )
            if same_signature and previous["sha256"] and not force_hash:
                counters["metadata_only"] += 1
                continue

            digest = sha256_file(path)
            counters["hashed"] += 1
            now = utc_now()

            if previous is None:
                db.execute(
                    """INSERT INTO files
                       (path,filename,size,sha256,downloaded_at,verification_status,
                        mtime_ns,inode,device,first_seen)
                       VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (
                        relative, path.name, stat.st_size, digest, now, "DISCOVERED",
                        stat.st_mtime_ns, getattr(stat, "st_ino", None),
                        getattr(stat, "st_dev", None), now
                    ),
                )
                counters["new"] += 1
            else:
                status = "VERIFIED"
                if previous["sha256"] and previous["sha256"] != digest:
                    status = "CHANGED"
                    db.execute(
                        """INSERT INTO file_versions
                           (file_id,previous_sha256,previous_size,observed_at,reason)
                           VALUES(?,?,?,?,?)""",
                        (
                            previous["id"], previous["sha256"], previous["size"],
                            now, "SHA-256 differs from the previous indexed version"
                        ),
                    )
                    db.execute("DELETE FROM file_text WHERE file_id=?", (previous["id"],))
                    try:
                        db.execute("DELETE FROM file_text_fts WHERE path=?", (relative,))
                    except sqlite3.OperationalError:
                        pass
                    counters["changed"] += 1
                elif previous["verification_status"] in ("CHANGED", "SUPERSEDED"):
                    # Preserve conflict/superseded states during routine or deep re-hash.
                    status = previous["verification_status"]
                    counters["verified"] += 1
                else:
                    counters["verified"] += 1

                db.execute(
                    """UPDATE files SET filename=?,size=?,sha256=?,verification_status=?,
                       mtime_ns=?,inode=?,device=?,downloaded_at=COALESCE(downloaded_at,?)
                       WHERE id=?""",
                    (
                        path.name, stat.st_size, digest, status,
                        stat.st_mtime_ns, getattr(stat, "st_ino", None),
                        getattr(stat, "st_dev", None), now, previous["id"]
                    ),
                )

            if counters["seen"] % 100 == 0:
                db.commit()
                log("info", "Inventoried {} files; {} hashed".format(
                    counters["seen"], counters["hashed"]
                ))
        except Exception as exc:
            counters["errors"] += 1
            log("error", "Inventory failed: {}: {}".format(path, exc))

    # DB rows outside controlled metadata folders that no longer exist are retained as MISSING.
    for relative, previous in known.items():
        first_part = Path(relative).parts[0] if Path(relative).parts else ""
        if first_part in CONTROL_DIRECTORIES:
            continue
        if relative not in seen:
            db.execute(
                "UPDATE files SET verification_status='MISSING' WHERE id=?",
                (previous["id"],),
            )
            counters["missing"] += 1

    # Rebuild duplicate groups from verified hashes; duplicates are never deleted.
    db.execute("UPDATE files SET duplicate_group=NULL")
    duplicate_rows = db.execute(
        """SELECT sha256,COUNT(*) AS n FROM files
           WHERE sha256 IS NOT NULL AND verification_status!='MISSING'
           GROUP BY sha256 HAVING COUNT(*)>1"""
    ).fetchall()
    for row in duplicate_rows:
        group = row["sha256"][:16]
        db.execute(
            "UPDATE files SET duplicate_group=? WHERE sha256=?",
            (group, row["sha256"]),
        )

    db.commit()
    set_archive_state(db, "last_inventory_at", utc_now())
    set_archive_state(db, "last_inventory_force_hash", "1" if force_hash else "0")

    print("Seen:          ", counters["seen"])
    print("New:           ", counters["new"])
    print("Changed:       ", counters["changed"])
    print("Already indexed:", counters["metadata_only"])
    print("Hash computed: ", counters["hashed"])
    print("Missing:       ", counters["missing"])
    print("Errors:        ", counters["errors"])
    return counters


def verify_inventory(root: Path, db):
    """Deep verification: force SHA-256 calculation for every indexed archive file."""
    print("\\n[DEEP VERIFY] Recalculating all file hashes")
    result = inventory(root, db, force_hash=True)
    set_archive_state(db, "last_full_hash_at", utc_now())
    event(
        db,
        "INFO",
        "DEEP_VERIFY",
        json.dumps(result, ensure_ascii=False),
    )
    return result


# ============================================================
# DOWNLOAD PATHS
# ============================================================

def source_folder(row):
    return candidate_directory(
        row["source_type"] or "secondary"
    )


def unique_path(directory: Path, filename: str, url: str):
    """Choose a path without overwriting an existing file or prior version."""
    directory.mkdir(parents=True, exist_ok=True)
    candidate = directory / safe_filename(filename)
    if not candidate.exists():
        return candidate

    suffix = hashlib.sha256(url.encode("utf-8")).hexdigest()[:10]
    stem, ext = candidate.stem, candidate.suffix
    candidate = directory / "{}_{}{}".format(stem, suffix, ext)
    if not candidate.exists():
        return candidate

    sequence = 2
    while True:
        versioned = directory / "{}_{}_v{}{}".format(stem, suffix, sequence, ext)
        if not versioned.exists():
            return versioned
        sequence += 1


def validate_document_payload(path: Path):
    """Validate the file signature before it enters the permanent archive."""
    suffix = path.suffix.lower()
    try:
        with path.open("rb") as handle:
            head = handle.read(65536)
    except OSError:
        return False, "cannot-read-payload"

    if not head:
        return False, "empty-payload"

    if suffix == ".pdf":
        return (b"%PDF-" in head[:1024], "pdf-signature")
    if suffix in (".docx", ".xlsx", ".pptx", ".odt", ".ods"):
        return (zipfile.is_zipfile(path), "office-zip-signature")
    if suffix in (".doc", ".xls", ".ppt"):
        return (head.startswith(bytes.fromhex("D0CF11E0A1B11AE1")), "ole-signature")
    if suffix == ".rtf":
        return (head.lstrip().lower().startswith(b"{\\rtf"), "rtf-signature")

    if b"\x00" in head:
        return False, "binary-content-in-text-file"
    lowered = head.lstrip().lower()
    if lowered.startswith((b"<!doctype html", b"<html", b"<head", b"<body")):
        return False, "html-error-page"

    if suffix == ".json":
        return (lowered.startswith((b"{", b"[")), "json-prefix")
    if suffix == ".xml":
        return (lowered.startswith(b"<"), "xml-prefix")
    if suffix in (".txt", ".csv"):
        try:
            head.decode("utf-8")
        except UnicodeDecodeError:
            # Common legacy US federal text exports may use Windows-1252.
            try:
                head.decode("cp1252")
            except UnicodeDecodeError:
                return False, "invalid-text-encoding"
        return True, "text-payload"

    # Unknown extension should never reach here, but fail closed.
    return False, "unsupported-signature"


def filename_from_headers(headers, url):
    disposition = headers.get("Content-Disposition")

    if disposition:
        message = Message()
        message["Content-Disposition"] = disposition

        filename = message.get_filename()

        if filename:
            return safe_filename(filename)

    return filename_from_url(url)


# ============================================================
# RESUMABLE DOWNLOAD
# ============================================================

def download_one(root: Path, db, row):
    url = row["url"]

    if row["manual_review"]:
        log("warning", f"Manual review required; skipped: {url}")
        return False

    if not row["download_enabled"]:
        log("info", f"Source download is not enabled: {url}")
        return False

    if not row["download_approved"]:
        log("info", f"Document has not been approved for download: {url}")
        return False

    if not row["source_enabled"]:
        log("info", f"Source download has been disabled: {url}")
        return False

    if not is_safe_document_candidate(row):
        log("warning", f"Blocked non-text/media/archive download: {url}")
        return False

    usage = shutil.disk_usage(root)
    expected_size = row["expected_size"]
    if expected_size is not None and expected_size > MAX_FILE_BYTES:
        log("warning", f"Blocked file larger than MAX_FILE_BYTES: {url}")
        return False
    if usage.free <= MIN_FREE_SPACE_BYTES:
        log("warning", f"Preserving minimum free-space reserve; skipped: {url}")
        return False
    if expected_size is not None and usage.free - expected_size < MIN_FREE_SPACE_BYTES:
        log("warning", f"Download would violate free-space reserve; skipped: {url}")
        return False

    folder = root / source_folder(row)

    filename = row["filename"] or filename_from_url(url)

    destination = unique_path(
        folder,
        filename,
        url,
    )

    # If a record already exists for this URL and its file is present,
    # verify it instead of downloading another copy.

    existing = db.execute(
        """
        SELECT *
        FROM files
        WHERE url=?
        ORDER BY id DESC
        LIMIT 1
        """,
        (url,),
    ).fetchone()

    if existing:
        existing_path = root / existing["path"]

        if existing_path.exists():
            try:
                current_hash = sha256_file(existing_path)

                if current_hash == existing["sha256"] and not row["recovery_approved"]:
                    log("info", f"Already verified: {existing['path']}")
                    return True

            except Exception:
                pass

    part = destination.with_name(destination.name + ".part")

    headers = {}

    offset = part.stat().st_size if part.exists() else 0

    if offset:
        headers["Range"] = f"bytes={offset}-"

    log("info", f"DOWNLOAD: {url}")

    try:
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                **headers,
            },
        )

        response = urllib.request.urlopen(
            request,
            timeout=DOWNLOAD_TIMEOUT,
        )

        status = response.getcode()

        # If the server ignores Range and returns a full response,
        # restart from zero instead of appending duplicate bytes.

        if offset and status != 206:
            response.close()
            offset = 0
            part.unlink(missing_ok=True)

            request = urllib.request.Request(
                url,
                headers={"User-Agent": USER_AGENT},
            )

            response = urllib.request.urlopen(
                request,
                timeout=DOWNLOAD_TIMEOUT,
            )

        headers_obj = response.headers

        filename = filename_from_headers(
            headers_obj,
            url,
        )
        response_check = dict(row)
        response_check["filename"] = filename
        response_check["content_type"] = headers_obj.get("Content-Type", row["content_type"] or "")
        if not is_safe_document_candidate(response_check):
            response.close()
            raise IOError("Server returned a non-approved media or archive type")

        if filename != destination.name:
            new_destination = unique_path(
                folder,
                filename,
                url,
            )

            destination = new_destination
            part = destination.with_name(
                destination.name + ".part"
            )

        content_length = headers_obj.get("Content-Length")

        expected_response_size = (
            int(content_length)
            if content_length and content_length.isdigit()
            else None
        )

        etag = headers_obj.get("ETag")
        last_modified = headers_obj.get("Last-Modified")

        mode = "ab" if offset and status == 206 else "wb"

        downloaded_this_session = 0

        with part.open(mode) as handle:

            while True:
                block = response.read(CHUNK_SIZE)

                if not block:
                    break

                current_size = (part.stat().st_size if part.exists() else 0) + len(block)
                if current_size > MAX_FILE_BYTES:
                    raise IOError("Download exceeded MAX_FILE_BYTES")
                if shutil.disk_usage(root).free - len(block) < MIN_FREE_SPACE_BYTES:
                    raise IOError("Download stopped to preserve minimum free-space reserve")
                handle.write(block)
                downloaded_this_session += len(block)

        response.close()

        actual_size = part.stat().st_size

        # Content-Length refers to the response body.
        # For a resumed 206 response, compare the newly received bytes.

        if (
            expected_response_size is not None
            and downloaded_this_session != expected_response_size
        ):
            raise IOError(
                "Downloaded response length mismatch: "
                f"expected {expected_response_size}, "
                f"received {downloaded_this_session}"
            )

        if actual_size <= 0:
            raise IOError("Downloaded file is empty")

        valid_payload, payload_reason = validate_document_payload(part)
        if not valid_payload:
            quarantine = root / "99_STAGING" / "QUARANTINE"
            quarantine.mkdir(parents=True, exist_ok=True)
            rejected = quarantine / "{}_{}.rejected".format(
                safe_filename(part.stem), datetime.now().strftime("%Y%m%d_%H%M%S")
            )
            part.replace(rejected)
            event(
                db, "WARN", "DOWNLOAD_QUARANTINED",
                "Rejected payload signature: {}".format(payload_reason), url
            )
            raise IOError("Payload failed document signature check: {}".format(payload_reason))

        digest = sha256_file(part)

        destination.parent.mkdir(parents=True, exist_ok=True)
        part.replace(destination)

        relative = str(destination.relative_to(root))

        duplicate = db.execute(
            "SELECT path FROM files WHERE sha256=? LIMIT 1",
            (digest,),
        ).fetchone()

        duplicate_group = digest[:16] if duplicate else None

        db.execute(
            """
            INSERT INTO files
            (
                candidate_id,
                source_id,
                url,
                path,
                filename,
                size,
                sha256,
                etag,
                last_modified,
                downloaded_at,
                verification_status,
                duplicate_group
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(path) DO UPDATE SET
                size=excluded.size,
                sha256=excluded.sha256,
                etag=excluded.etag,
                last_modified=excluded.last_modified,
                downloaded_at=excluded.downloaded_at,
                verification_status='VERIFIED',
                duplicate_group=excluded.duplicate_group
            """,
            (
                row["id"],
                row["source_id"],
                url,
                relative,
                destination.name,
                actual_size,
                digest,
                etag,
                last_modified,
                utc_now(),
                "VERIFIED",
                duplicate_group,
            ),
        )

        db.execute(
            """
            UPDATE candidates
            SET filename=?
            WHERE id=?
            """,
            (
                destination.name,
                row["id"],
            ),
        )

        # Retain the old changed copy but mark it superseded by this re-acquisition.
        db.execute(
            """UPDATE files SET verification_status='SUPERSEDED'
               WHERE url=? AND path<>?
                 AND verification_status IN ('CHANGED','MISSING','VERIFIED')""",
            (url, relative),
        )
        db.execute(
            "UPDATE candidates SET recovery_approved=0 WHERE id=?",
            (row["id"],),
        )
        db.commit()

        log(
            "info",
            f"COMPLETE: {relative} "
            f"({format_bytes(actual_size)}) "
            f"SHA256={digest}",
        )

        event(
            db,
            "INFO",
            "DOWNLOAD_COMPLETE",
            f"{relative}; size={actual_size}; sha256={digest}",
            url,
        )

        return True

    except urllib.error.HTTPError as exc:

        log(
            "error",
            f"HTTP ERROR {exc.code}: {url}",
        )

        db.execute(
            """
            UPDATE candidates
            SET status=?, error=?, last_checked=?
            WHERE id=?
            """,
            (
                exc.code,
                str(exc),
                utc_now(),
                row["id"],
            ),
        )

        db.commit()

        event(
            db,
            "ERROR",
            "DOWNLOAD_HTTP_ERROR",
            str(exc),
            url,
        )

        return False

    except Exception as exc:

        log(
            "error",
            f"DOWNLOAD FAILED: {url}: {exc}",
        )

        db.execute(
            """
            UPDATE candidates
            SET error=?, last_checked=?
            WHERE id=?
            """,
            (
                str(exc),
                utc_now(),
                row["id"],
            ),
        )

        db.commit()

        event(
            db,
            "ERROR",
            "DOWNLOAD_ERROR",
            str(exc),
            url,
        )

        return False


# ============================================================
# DOWNLOAD QUEUE
# ============================================================

def download_all(root: Path, db, approval_confirmed=False, candidate_ids=None):
    plan = plan_downloads(db, root)
    rows = plan["rows"]

    if candidate_ids is not None:
        selected_ids = set(candidate_ids)
        rows = [row for row in rows if row["id"] in selected_ids]
        known_size = sum(row["expected_size"] or 0 for row in rows)
        unknown_count = sum(1 for row in rows if row["expected_size"] is None)
        print("\nRECOVERY DOWNLOAD QUEUE")
        print("-" * 50)
        print("Selected approved candidates:", len(rows))
        print("Known total size:", format_bytes(known_size))
        print("Unknown sizes:", unknown_count)
    else:
        print("\nDOWNLOAD QUEUE")
        print("-" * 50)
        print("Items:", len(rows))
        known_size, unknown_count = estimate_download(db, root)

    if not rows:
        print("Nothing new or missing is approved for download.")
        if plan["conflicts"]:
            print("Changed local files need review; they will not be overwritten.")
        return

    usage = disk_status(root)

    if known_size > usage.free:
        print("\nWARNING: Known download size exceeds free space.")
        print("The archive may not fit on this filesystem.")

        if not ask_yes_no("Continue anyway?", False):
            return

    elif known_size > usage.free * 0.9:
        print("\nWARNING: Download will consume most free space.")

        if not ask_yes_no("Continue anyway?", False):
            return

    if unknown_count:
        print(
            "\nSome resources have unknown sizes. "
            "The final download size may be larger."
        )

    if not approval_confirmed and not ask_yes_no(
        "Start downloading the available archive?",
        False,
    ):
        print("\nDownload cancelled. Existing files remain untouched.")
        inventory(root, db, force_hash=False)
        return

    completed = 0
    failed = 0

    for index, row in enumerate(rows, 1):

        print(
            f"\n[{index}/{len(rows)}] "
            f"{row['source_name'] or 'Unknown source'}"
        )

        success = False

        for attempt in range(1, RETRY_ATTEMPTS + 1):

            success = download_one(root, db, row)

            if success:
                break

            if attempt < RETRY_ATTEMPTS:
                log(
                    "warning",
                    f"Retry {attempt}/{RETRY_ATTEMPTS}: {row['url']}",
                )

                time.sleep(RETRY_DELAY * attempt)

        if success:
            completed += 1
        else:
            failed += 1

        time.sleep(DOWNLOAD_DELAY)

    print("\nDOWNLOAD SUMMARY")
    print("-" * 50)
    print("Completed:", completed)
    print("Failed:   ", failed)

    inventory(root, db, force_hash=False)


# ============================================================
# RETRY FAILED URLS
# ============================================================

def retry_failed_urls(root: Path, db):
    rows = db.execute(
        """
        SELECT c.*, s.name AS source_name,
               s.source_type AS source_type,
               s.trust_level AS trust_level,
               s.auto_download AS source_enabled
        FROM candidates c
        LEFT JOIN sources s ON s.id=c.source_id
        WHERE
            c.status IS NULL
            OR c.status < 200
            OR c.status >= 400
            OR c.error IS NOT NULL
        ORDER BY c.id
        """
    ).fetchall()

    print("\nFAILED URLS:", len(rows))

    if not rows:
        print("No failed URLs.")
        return

    for row in rows:
        print(
            f"[{row['status']}] {row['url']} "
            f":: {row['error'] or ''}"
        )

    if not ask_yes_no("Retry these URLs?", False):
        return

    for index, row in enumerate(rows, 1):

        print(f"\n[{index}/{len(rows)}] {row['url']}")

        success = False

        for attempt in range(1, RETRY_ATTEMPTS + 1):

            status, ctype, size, final_url, error = probe_url(
                row["url"]
            )

            db.execute(
                """
                UPDATE candidates
                SET status=?,
                    content_type=?,
                    expected_size=?,
                    last_checked=?,
                    error=?
                WHERE id=?
                """,
                (
                    status,
                    ctype,
                    size,
                    utc_now(),
                    error,
                    row["id"],
                ),
            )

            db.commit()

            if is_success(status):
                success = True
                break

            time.sleep(RETRY_DELAY * attempt)

        if success and row["download_enabled"] and row["download_approved"] and row["source_enabled"] and not row["manual_review"]:
            refreshed = db.execute(
                """
                SELECT c.*, s.name AS source_name,
                       s.source_type AS source_type,
                       s.trust_level AS trust_level
                FROM candidates c
                LEFT JOIN sources s ON s.id=c.source_id
                WHERE c.id=?
                """,
                (row["id"],),
            ).fetchone()

            download_one(root, db, refreshed)

    inventory(root, db)
    verify_inventory(root, db)


class _VisibleTextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() in ("script", "style", "noscript"):
            self.hidden_depth += 1

    def handle_endtag(self, tag):
        if tag.lower() in ("script", "style", "noscript") and self.hidden_depth:
            self.hidden_depth -= 1

    def handle_data(self, data):
        if not self.hidden_depth and data.strip():
            self.parts.append(data.strip())


def _decode_text(data):
    for encoding in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _extract_office_xml(path):
    fragments = []
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            wanted = []
            suffix = path.suffix.lower()
            if suffix == ".docx":
                wanted = ["word/document.xml"]
            elif suffix == ".pptx":
                wanted = sorted(
                    name for name in names
                    if name.startswith("ppt/slides/slide") and name.endswith(".xml")
                )
            elif suffix == ".xlsx":
                wanted = ["xl/sharedStrings.xml"]
                wanted += sorted(
                    name for name in names
                    if name.startswith("xl/worksheets/sheet") and name.endswith(".xml")
                )
            elif suffix in (".odt", ".ods"):
                wanted = ["content.xml"]
            for name in wanted:
                if name not in names:
                    continue
                raw = archive.read(name)
                root = ET.fromstring(raw)
                for element in root.iter():
                    if element.text and element.text.strip():
                        fragments.append(element.text.strip())
    except (OSError, zipfile.BadZipFile, ET.ParseError, KeyError):
        return None
    return "\n".join(fragments) if fragments else None


def _ocr_pdf(path, max_pages=3):
    """Opt-in OCR with a hard page cap; OCR is never the default index path."""
    pdftoppm = shutil.which("pdftoppm")
    tesseract = shutil.which("tesseract")
    pdfinfo = shutil.which("pdfinfo")
    if not (pdftoppm and tesseract and pdfinfo):
        return None

    try:
        info = subprocess.run(
            [pdfinfo, str(path)], capture_output=True, timeout=15, check=False
        )
        info_text = _decode_text(info.stdout + b"\n" + info.stderr)
        match = re.search(r"^Pages:\s+(\d+)", info_text, re.M)
        pages = int(match.group(1)) if match else 0
        if pages <= 0:
            return None
        if pages > max_pages:
            pages = max_pages

        languages_result = subprocess.run(
            [tesseract, "--list-langs"], capture_output=True, timeout=20, check=False
        )
        language_text = _decode_text(languages_result.stdout + b"\n" + languages_result.stderr)
        available = set(re.findall(r"^[a-z]{3}$", language_text, re.M))
        language = "eng+rus" if {"eng", "rus"}.issubset(available) else ("eng" if "eng" in available else "osd")

        extracted = []
        with tempfile.TemporaryDirectory(prefix="epstein_ocr_") as temporary:
            temp = Path(temporary)
            for page in range(1, pages + 1):
                prefix = temp / "page"
                rendered = subprocess.run(
                    [
                        pdftoppm, "-f", str(page), "-l", str(page),
                        "-r", "160", "-png", "-singlefile",
                        str(path), str(prefix),
                    ],
                    capture_output=True, timeout=15, check=False,
                )
                image_path = temp / "page.png"
                if rendered.returncode != 0 or not image_path.exists():
                    continue
                result = subprocess.run(
                    [tesseract, str(image_path), "stdout", "-l", language],
                    capture_output=True, timeout=20, check=False,
                )
                if result.returncode == 0:
                    text = _decode_text(result.stdout).strip()
                    if text:
                        extracted.append(text)
                image_path.unlink(missing_ok=True)
        return "\n\n".join(extracted) if extracted else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def extract_text_for_search(path: Path, allow_ocr=False):
    """Best-effort local extraction; OCR is opt-in because it is expensive."""
    suffix = path.suffix.lower()
    try:
        if suffix in (".txt", ".csv", ".json", ".xml", ".md", ".rtf", ".html", ".htm"):
            if path.stat().st_size > 32 * 1024 * 1024:
                return None, "skipped-large-text"
            text = _decode_text(path.read_bytes())
            if suffix in (".html", ".htm"):
                parser = _VisibleTextParser()
                parser.feed(text)
                text = "\n".join(parser.parts)
            elif suffix == ".rtf":
                text = re.sub(r"\\'[0-9a-fA-F]{2}", " ", text)
                text = re.sub(r"\\[a-zA-Z]+-?\d* ?", " ", text)
                text = text.replace("{", " ").replace("}", " ")
            return text.strip() or None, "stdlib-text"

        if suffix in (".docx", ".pptx", ".xlsx", ".odt", ".ods"):
            text = _extract_office_xml(path)
            return text, "zip-xml"

        if suffix == ".pdf":
            executable = shutil.which("pdftotext")
            if executable:
                result = subprocess.run(
                    [executable, "-layout", str(path), "-"],
                    capture_output=True, timeout=60, check=False,
                )
                text = _decode_text(result.stdout).strip()
                if result.returncode == 0 and len(text) >= 20:
                    return text, "pdftotext"
            if allow_ocr:
                text = _ocr_pdf(path, max_pages=3)
                if text:
                    return text, "tesseract-ocr"
                return None, "ocr-no-text"
            return None, "no-pdf-text-layer"

        if suffix in (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"):
            if not allow_ocr:
                return None, "ocr-disabled"
            tesseract = shutil.which("tesseract")
            if tesseract:
                languages_result = subprocess.run(
                    [tesseract, "--list-langs"],
                    capture_output=True, timeout=20, check=False,
                )
                language_text = _decode_text(languages_result.stdout + b"\\n" + languages_result.stderr)
                available = set(re.findall(r"^[a-z]{3}$", language_text, re.M))
                language = "eng+rus" if {"eng", "rus"}.issubset(available) else "eng"
                result = subprocess.run(
                    [tesseract, str(path), "stdout", "-l", language],
                    capture_output=True, timeout=120, check=False,
                )
                if result.returncode == 0:
                    text = _decode_text(result.stdout).strip()
                    return text or None, "tesseract-ocr"
        return None, "unsupported-format"
    except (OSError, subprocess.TimeoutExpired, zipfile.BadZipFile):
        return None, "extraction-error"


def content_index_status(db):
    total = db.execute(
        "SELECT COUNT(*) FROM files WHERE verification_status!='MISSING'"
    ).fetchone()[0]
    indexed = db.execute(
        """SELECT COUNT(*) FROM file_text_status s
           JOIN files f ON f.id=s.file_id
           WHERE s.status='INDEXED' AND s.sha256=f.sha256
             AND f.verification_status!='MISSING'"""
    ).fetchone()[0]
    skipped = db.execute(
        """SELECT COUNT(*) FROM file_text_status s
           JOIN files f ON f.id=s.file_id
           WHERE s.status IN ('NO_TEXT','UNSUPPORTED','OCR_DISABLED','ERROR')
             AND s.sha256=f.sha256 AND f.verification_status!='MISSING'"""
    ).fetchone()[0]
    pending = max(0, total - indexed - skipped)
    ocr_pending = db.execute(
        """SELECT COUNT(*) FROM file_text_status s
           JOIN files f ON f.id=s.file_id
           WHERE s.status IN ('OCR_DISABLED','NO_TEXT')
             AND s.sha256=f.sha256 AND f.verification_status!='MISSING'"""
    ).fetchone()[0]
    return {
        "total": total, "indexed": indexed, "skipped": skipped,
        "pending": pending, "ocr_pending": ocr_pending
    }


def index_search_content(root: Path, db, max_files=50, max_seconds=120, allow_ocr=False):
    """Resume a bounded batch. Every file outcome is committed immediately."""
    print("\n[CONTENT INDEX] Resumable local text extraction")
    print("Batch limit: {} files / {} seconds".format(max_files, max_seconds))
    print("OCR:", "enabled (max 3 pages per PDF)" if allow_ocr else "disabled for speed")
    started = time.monotonic()
    processed = 0
    indexed = 0
    skipped = 0
    errors = 0

    paths = iter_archive_files(root)
    for path in paths:
        if processed >= max_files or time.monotonic() - started >= max_seconds:
            break
        relative = str(path.relative_to(root))
        file_row = db.execute(
            """SELECT id,sha256,verification_status FROM files
               WHERE path=?""",
            (relative,),
        ).fetchone()
        if not file_row or file_row["verification_status"] == "MISSING" or not file_row["sha256"]:
            continue

        previous = db.execute(
            "SELECT sha256,status FROM file_text_status WHERE file_id=?",
            (file_row["id"],),
        ).fetchone()
        if previous and previous["sha256"] == file_row["sha256"]:
            retry_for_ocr = allow_ocr and previous["status"] in ("OCR_DISABLED", "NO_TEXT")
            if not retry_for_ocr:
                continue

        # If a file changed, remove stale searchable text before attempting extraction.
        db.execute("DELETE FROM file_text WHERE file_id=?", (file_row["id"],))
        try:
            db.execute("DELETE FROM file_text_fts WHERE path=?", (relative,))
        except sqlite3.OperationalError:
            pass

        text, method = extract_text_for_search(path, allow_ocr=allow_ocr)
        now = utc_now()
        if text:
            text = text[:5_000_000]
            db.execute(
                """INSERT INTO file_text
                   (file_id,path,sha256,extraction_method,extracted_at,character_count,content)
                   VALUES(?,?,?,?,?,?,?)
                   ON CONFLICT(file_id) DO UPDATE SET
                     path=excluded.path,sha256=excluded.sha256,
                     extraction_method=excluded.extraction_method,
                     extracted_at=excluded.extracted_at,
                     character_count=excluded.character_count,
                     content=excluded.content""",
                (file_row["id"], relative, file_row["sha256"], method, now, len(text), text),
            )
            try:
                db.execute(
                    "INSERT INTO file_text_fts(path,content) VALUES(?,?)",
                    (relative, text),
                )
            except sqlite3.OperationalError:
                pass
            status = "INDEXED"
            indexed += 1
        else:
            if method == "extraction-error":
                status = "ERROR"
                errors += 1
            elif method in ("unsupported-format", "no-pdf-text-layer"):
                status = "NO_TEXT"
                skipped += 1
            elif method in ("ocr-disabled", "no-pdf-extractor"):
                status = "OCR_DISABLED"
                skipped += 1
            else:
                status = "UNSUPPORTED"
                skipped += 1

        db.execute(
            """INSERT INTO file_text_status
               (file_id,path,sha256,status,extraction_method,attempted_at,character_count,error)
               VALUES(?,?,?,?,?,?,?,?)
               ON CONFLICT(file_id) DO UPDATE SET
                 path=excluded.path,sha256=excluded.sha256,status=excluded.status,
                 extraction_method=excluded.extraction_method,
                 attempted_at=excluded.attempted_at,
                 character_count=excluded.character_count,error=excluded.error""",
            (file_row["id"], relative, file_row["sha256"], status, method, now,
             len(text) if text else 0, method if status == "ERROR" else None),
        )
        # Durable checkpoint after every file: interruption cannot lose prior work.
        db.commit()
        processed += 1
        if processed % 10 == 0:
            state = content_index_status(db)
            print(
                "Batch: {} processed; total indexed {}; skipped {}; pending {}.".format(
                    processed, state["indexed"], state["skipped"], state["pending"]
                )
            )

    db.commit()
    state = content_index_status(db)
    set_archive_state(db, "last_content_index_at", utc_now())
    summary = {
        "processed_this_batch": processed,
        "indexed_this_batch": indexed,
        "skipped_this_batch": skipped,
        "errors_this_batch": errors,
        "total": state["total"],
        "indexed_total": state["indexed"],
        "skipped_total": state["skipped"],
        "pending": state["pending"],
        "ocr_enabled": bool(allow_ocr),
        "more_batches_required": state["pending"] > 0,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def search_files(db, query, limit=50):
    pattern = "%" + query.strip().lower() + "%"
    return db.execute(
        """SELECT path,filename,size,sha256,verification_status,url
           FROM files
           WHERE lower(path) LIKE ? OR lower(filename) LIKE ?
              OR lower(COALESCE(url,'')) LIKE ?
              OR lower(COALESCE(sha256,'')) LIKE ?
           ORDER BY path LIMIT ?""",
        (pattern, pattern, pattern, pattern, limit),
    ).fetchall()


def search_content(db, query, limit=50):
    fts = get_archive_state(db, "fts5_available", "0") == "1"
    if fts:
        phrase = '"' + query.replace('"', '""') + '"'
        try:
            rows = db.execute(
                """SELECT f.path,f.size,f.verification_status,
                          snippet(file_text_fts,1,'[',']',' … ',12) AS excerpt
                   FROM file_text_fts
                   JOIN file_text t ON t.path=file_text_fts.path
                   JOIN files f ON f.id=t.file_id AND f.sha256=t.sha256
                   WHERE file_text_fts MATCH ?
                     AND f.verification_status!='MISSING'
                   LIMIT ?""",
                (phrase, limit),
            ).fetchall()
            if rows:
                return rows
        except sqlite3.OperationalError:
            pass

    pattern = "%" + query.lower() + "%"
    return db.execute(
        """SELECT f.path,f.size,f.verification_status,
                  substr(t.content,max(1,instr(lower(t.content),?)-100),300) AS excerpt
           FROM file_text t JOIN files f ON f.id=t.file_id
           WHERE lower(t.content) LIKE ?
             AND t.sha256=f.sha256
             AND f.verification_status!='MISSING'
           LIMIT ?""",
        (query.lower(), pattern, limit),
    ).fetchall()


def search_menu(root: Path, db):
    while True:
        state = content_index_status(db)
        print("\nSEARCH")
        print("[1] По имени файла, пути, URL или SHA-256")
        print("[2] По уже проиндексированному содержимому")
        print("[3] Продолжить / возобновить индексацию (пакет до 50 файлов или 2 минут)")
        print("[4] OCR при индексации (медленно; PDF максимум 50 страниц на файл)")
        print("[0] Назад")
        print(
            "Индекс содержимого: {}/{}; пропущено {}; ожидают {}.".format(
                state["indexed"], state["total"], state["skipped"], state["pending"]
            )
        )
        choice = input("Выбор: ").strip()
        if choice == "0":
            return
        if choice in ("1", "2"):
            query = input("Поисковый запрос: ").strip()
            if not query:
                continue
            if choice == "1":
                results = search_files(db, query)
                print("\nНайдено:", len(results))
                for row in results:
                    print(
                        "{} | {} | {} | {}".format(
                            row["path"], format_bytes(row["size"]),
                            row["verification_status"], row["url"] or ""
                        )
                    )
            else:
                results = search_content(db, query)
                print("\nНайдено:", len(results))
                if state["pending"]:
                    print(
                        "Индекс неполный: {} файлов ещё ожидают обработки. "
                        "Поиск выполнен по уже сохранённой части.".format(state["pending"])
                    )
                for row in results:
                    print(
                        "{} | {} | {}".format(
                            row["path"], format_bytes(row["size"]),
                            (row["excerpt"] or "").replace("\n", " ")[:300]
                        )
                    )
        elif choice == "3":
            if state["pending"] == 0:
                print("Все файлы обработаны; новых файлов для индексации нет.")
                continue
            index_search_content(root, db, max_files=50, max_seconds=120, allow_ocr=False)
        elif choice == "4":
            if state["ocr_pending"] == 0:
                print("Нет файлов, ожидающих OCR. Сначала выполните обычную индексацию.")
                continue
            if assistant_prompt(
                db, "enable_ocr_indexing",
                {"ocr_pending": state["ocr_pending"]},
                "OCR может быть очень медленным. Обработка ограничена первыми 3 страницами PDF; "
                "результат сохраняется после каждого файла.",
                "Включить OCR для следующего пакета?",
            ):
                index_search_content(root, db, max_files=1, max_seconds=120, allow_ocr=True)
        else:
            print("Неизвестный пункт.")


# ============================================================
# STATUS
# ============================================================

def show_status(root: Path, db):
    print("\nARCHIVE STATUS")
    print("=" * 60)

    source_count = db.execute(
        "SELECT COUNT(*) FROM sources"
    ).fetchone()[0]

    available_sources = db.execute(
        """
        SELECT COUNT(*) FROM sources
        WHERE status >= 200 AND status < 400
        """
    ).fetchone()[0]

    candidate_count = db.execute(
        "SELECT COUNT(*) FROM candidates"
    ).fetchone()[0]

    available_candidates = db.execute(
        """
        SELECT COUNT(*) FROM candidates
        WHERE status >= 200 AND status < 400
        """
    ).fetchone()[0]

    failed_candidates = db.execute(
        """
        SELECT COUNT(*) FROM candidates
        WHERE status IS NULL
           OR status < 200
           OR status >= 400
        """
    ).fetchone()[0]

    manual_count = db.execute(
        """
        SELECT COUNT(*) FROM candidates
        WHERE manual_review=1
        """
    ).fetchone()[0]

    file_count = db.execute(
        "SELECT COUNT(*) FROM files"
    ).fetchone()[0]

    total_size = db.execute(
        "SELECT SUM(size) FROM files"
    ).fetchone()[0] or 0

    print("Sources:             ", source_count)
    print("Available sources:   ", available_sources)
    print("Discovered URLs:     ", candidate_count)
    print("Available URLs:      ", available_candidates)
    print("Failed URLs:         ", failed_candidates)
    print("Manual review URLs:  ", manual_count)
    pending_approval_count = db.execute(
        """
        SELECT COUNT(*) FROM candidates
        WHERE status >= 200 AND status < 400
          AND download_enabled=1 AND download_approved=0
          AND manual_review=0 AND excluded_reason IS NULL
        """
    ).fetchone()[0]
    print("Pending approvals:   ", pending_approval_count)
    print("Local files:         ", file_count)
    print("Local file size:     ", format_bytes(total_size))

    disk_status(root)


# ============================================================
# MANIFEST EXPORT
# ============================================================

def export_manifests(root: Path, db):
    manifest_dir = root / "07_MANIFESTS"
    manifest_dir.mkdir(parents=True, exist_ok=True)

    candidates = db.execute(
        """
        SELECT c.*, s.name AS source_name,
               s.source_type, s.trust_level
        FROM candidates c
        LEFT JOIN sources s ON s.id=c.source_id
        ORDER BY c.id
        """
    ).fetchall()

    with (manifest_dir / "master_manifest.jsonl").open(
        "w",
        encoding="utf-8",
    ) as handle:

        for row in candidates:
            handle.write(
                json.dumps(
                    dict(row),
                    ensure_ascii=False,
                ) + "\n"
            )

    files = db.execute(
        "SELECT * FROM files ORDER BY path"
    ).fetchall()

    with (manifest_dir / "local_files.jsonl").open(
        "w",
        encoding="utf-8",
    ) as handle:

        for row in files:
            handle.write(
                json.dumps(
                    dict(row),
                    ensure_ascii=False,
                ) + "\n"
            )

    sources = db.execute(
        "SELECT * FROM sources ORDER BY id"
    ).fetchall()

    with (manifest_dir / "sources.json").open(
        "w",
        encoding="utf-8",
    ) as handle:

        json.dump(
            [dict(row) for row in sources],
            handle,
            ensure_ascii=False,
            indent=2,
        )

    failed = db.execute(
        """
        SELECT url, status, error, last_checked
        FROM candidates
        WHERE status IS NULL
           OR status < 200
           OR status >= 400
        """
    ).fetchall()

    with (manifest_dir / "failed_urls.json").open(
        "w",
        encoding="utf-8",
    ) as handle:

        json.dump(
            [dict(row) for row in failed],
            handle,
            ensure_ascii=False,
            indent=2,
        )

    duplicates = db.execute(
        """
        SELECT duplicate_group, COUNT(*) AS count,
               GROUP_CONCAT(path, ' | ') AS paths
        FROM files
        WHERE duplicate_group IS NOT NULL
        GROUP BY duplicate_group
        """
    ).fetchall()

    with (manifest_dir / "duplicates.json").open(
        "w",
        encoding="utf-8",
    ) as handle:

        json.dump(
            [dict(row) for row in duplicates],
            handle,
            ensure_ascii=False,
            indent=2,
        )

    print("Manifests exported to:", manifest_dir)


# ============================================================
# DISCOVERY WORKFLOW
# ============================================================

def run_discovery(root: Path, db):
    register_sources(db)
    disk_status(root)

    print("\n[PHASE 1] SOURCE CHECK")
    probe_sources(db)

    print("\n[PHASE 2] DISCOVERY")
    discover_all(db)

    print("\n[PHASE 3] CANDIDATE PREFLIGHT")
    probe_candidates(db)

    print("\n[PHASE 4] REVIEW SOURCE-BASED RECOVERY")
    review_recovery_candidates(root, db)

    print("\n[PHASE 5] REVIEW DOCUMENT APPROVALS")
    review_download_approvals(db)

    print("\n[PHASE 5] SIZE ESTIMATION")
    estimate_download(db, root)
    show_status(root, db)

    approved_rows = candidates_for_download(db)
    if approved_rows:
        download_all(root, db, approval_confirmed=True)
    else:
        print("\nNo approved, eligible documents are waiting for download.")

    export_manifests(root, db)
    set_archive_state(db, "last_source_discovery_at", utc_now())


# ============================================================
# MONITORING
# ============================================================

def monitor_mode(root: Path, db):
    print("\nMONITORING MODE")
    print("Interval:", MONITOR_INTERVAL_HOURS, "hours")
    print("Press CTRL+C to stop.")

    while True:
        try:
            print("\n" + "=" * 60)
            print("MONITOR CYCLE:", utc_now())
            print("=" * 60)

            register_sources(db)
            probe_sources(db)
            discover_all(db)
            probe_candidates(db)

            inventory(root, db)
            verify_inventory(root, db)

            export_manifests(root, db)

            log(
                "info",
                "Monitoring cycle completed.",
            )

            time.sleep(
                MONITOR_INTERVAL_HOURS * 3600
            )

        except KeyboardInterrupt:
            print("\nMonitoring stopped.")
            break

        except Exception as exc:
            log(
                "error",
                f"Monitoring cycle failed: {exc}",
            )

            time.sleep(60)


# ============================================================
# INITIALIZATION
# ============================================================

def review_recovery_candidates(root: Path, db):
    """Offer a source-based re-download for changed/missing linked archive files."""
    rows = db.execute(
        """SELECT f.id AS file_id,f.path,f.sha256,f.size,
                  CASE
                    WHEN f.verification_status IN ('CHANGED','MISSING')
                      THEN f.verification_status
                    WHEN c.expected_size IS NOT NULL AND f.size<>c.expected_size
                      THEN 'REMOTE_CHANGED'
                    ELSE f.verification_status
                  END AS verification_status,
                  f.url,c.id AS candidate_id,c.filename AS candidate_filename,
                  c.expected_size,c.status AS source_status,s.name AS source_name
           FROM files f
           JOIN candidates c ON c.url=f.url
           LEFT JOIN sources s ON s.id=c.source_id
           WHERE (
                    f.verification_status IN ('CHANGED','MISSING')
                    OR (c.expected_size IS NOT NULL AND f.size<>c.expected_size)
                 )
             AND f.url IS NOT NULL
             AND c.status>=200 AND c.status<400
             AND c.manual_review=0
             AND c.excluded_reason IS NULL
             AND s.auto_download=1
           ORDER BY f.path"""
    ).fetchall()

    if not rows:
        print("No changed, missing or remotely updated archive files with a known downloadable source.")
        return

    print("\nRECOVERY CANDIDATES")
    print("-" * 64)
    for row in rows:
        print(
            "{} | {} | {} | {}".format(
                row["verification_status"], row["path"],
                row["source_name"] or "Unknown source", row["url"]
            )
        )

    context = [
        {
            "file_id": row["file_id"],
            "path": row["path"],
            "state": row["verification_status"],
            "sha256": row["sha256"],
        }
        for row in rows
    ]
    if not assistant_prompt(
        db,
        "restore_changed_or_missing_files",
        context,
        "Найдены изменённые, отсутствующие или опубликованные в новой редакции документы. "
        "Можно повторно получить утверждённые публичные оригиналы. "
        "Существующие файлы не будут удаляться: если локальная копия ещё есть, "
        "новая версия будет сохранена отдельным файлом.",
        "Разрешить восстановление/повторное получение этих документов?",
    ):
        return

    candidate_ids = sorted({row["candidate_id"] for row in rows})
    db.executemany(
        """UPDATE candidates
           SET download_enabled=1,download_approved=1,recovery_approved=1
           WHERE id=?""",
        [(candidate_id,) for candidate_id in candidate_ids],
    )
    db.commit()
    record_assistant_activity(
        db,
        "restore_changed_or_missing_files",
        "Re-download changed/missing public documents from their recorded source URLs",
        "approved {} candidate records".format(len(candidate_ids)),
    )
    download_all(
        root, db, approval_confirmed=True, candidate_ids=candidate_ids
    )


def archive_check_workflow(root: Path, db):
    print("\nARCHIVE CHECK")
    print("-" * 64)
    disk_status(root)
    backup = backup_database(root, db)
    print("Database backup:", backup.relative_to(root))

    quick = inventory(root, db, force_hash=False)
    print("\nIncremental reconciliation:")
    print(json.dumps(quick, ensure_ascii=False, indent=2))

    if (
        quick["errors"] == 0
        and quick["hashed"] == quick["seen"]
        and get_archive_state(db, "initial_inventory_done") != "1"
    ):
        set_archive_state(db, "initial_inventory_done", "1")
        set_archive_state(db, "last_full_hash_at", utc_now())
        record_assistant_activity(
            db, "initial_inventory",
            "Initialize the local archive index",
            "completed from the Archive Check workflow",
        )

    active_files = db.execute(
        "SELECT COUNT(*) FROM files WHERE verification_status!='MISSING'"
    ).fetchone()[0]
    if active_files:
        context = {
            "files": active_files,
            "last_full_hash_at": get_archive_state(db, "last_full_hash_at"),
            "changed": quick["changed"],
            "missing": quick["missing"],
        }
        if assistant_prompt(
            db,
            "manual_archive_deep_check",
            context,
            "Глубокая проверка повторно вычислит SHA-256 для {} файлов. "
            "Это чтение данных без изменения оригиналов.".format(active_files),
            "Выполнить полную проверку целостности архива?",
        ):
            verify_inventory(root, db)

    review_recovery_candidates(root, db)
    export_manifests(root, db)
    print("\nArchive check finished.")


def synchronization_workflow(root: Path, db):
    print("\nSYNCHRONIZATION")
    print("-" * 64)
    run_discovery(root, db)


def main():
    banner()
    root = choose_root()
    initialize_layout(root)
    setup_logging(root)

    log("info", "Program root: {}".format(SCRIPT_DIR))
    log("info", "Archive root: {}".format(root))

    lock_path = acquire_lock(root)
    db = None
    try:
        db = connect_db(root)
        startup_assistant(root, db)

        while True:
            menu()
            choice = input("Выбор: ").strip()

            if choice == "1":
                synchronization_workflow(root, db)
            elif choice == "2":
                archive_check_workflow(root, db)
            elif choice == "3":
                search_menu(root, db)
            elif choice == "0":
                print("\nЗавершение работы.")
                break
            else:
                print("Неизвестный пункт.")

    except KeyboardInterrupt:
        print("\nПолучен Ctrl+C. Состояние сохранено; незавершённые .part файлы сохранены.")
    finally:
        if db is not None:
            try:
                db.commit()
                db.close()
            except Exception:
                pass
        release_lock(lock_path)
        print("\nEPSTEIN ARCHIVE closed.")


if __name__ == "__main__":
    main()
