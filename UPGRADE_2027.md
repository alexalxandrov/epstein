# Upgrade to the single-file Smart Loader v1.2

## Target layout

The executable must be placed directly in the root of the mounted archive partition. It creates and manages data only inside the sibling `EPSTEIN/` folder:

```text
<partition-root>/
├── loader.py
└── EPSTEIN/
    ├── 00_ADMIN/
    ├── 01_RAW_OFFICIAL/
    ├── 02_MEDIA_ARCHIVES/
    ├── 03_SECONDARY_ARCHIVES/
    ├── 04_COMMUNITY_RESEARCH/
    ├── 05_DERIVED/
    ├── 06_DATABASE/
    ├── 07_MANIFESTS/
    ├── 08_MONITORING/
    ├── 09_LOGS/
    └── 99_STAGING/
```

The old environment variable for choosing an arbitrary archive path is no longer used. The loader derives the partition root from `Path(__file__).resolve().parent` and sets archive storage to `partition-root/EPSTEIN`.

## Safe move from the previous archive location

1. Stop all loader processes.
2. Make a separate backup of the old archive and SQLite database.
3. Mount the new disk and identify its mount point and filesystem with `lsblk -f`.
4. Copy the existing archive contents into the new partition's `EPSTEIN/` folder. Preserve directory structure, filenames, permissions and timestamps where possible. Do not merge into an unrelated existing folder without reviewing conflicts.
5. Copy the new `loader.py` directly into the partition root, beside `EPSTEIN/`.
6. Run `python3 loader.py`.
7. Allow SQLite migration to create a consistent pre-migration backup under `EPSTEIN/00_ADMIN/db_backups/`.
8. Review the startup inventory. Existing files are not deleted. New/changed files are indexed and SHA-256 is recorded.
9. Run synchronization only after reviewing the source plan and file approvals.

The loader refuses to start if its own directory is not the root of the detected mounted partition, if the partition is read-only, or if the EPSTEIN directory is a symlink.

## Startup assistant

At every start, safe preparation runs first: directory checks, SQLite integrity check, disk diagnostics and incremental inventory. Potentially expensive operations are recommended with an explanation:
- first full inventory;
- periodic deep SHA-256 verification;
- source re-indexing;
- full content extraction/OCR for search.

Accepted/declined decisions are recorded in SQLite. An unchanged declined recommendation is not repeated on every launch.

## Menu

1. Synchronization
2. Archive check
3. Search by files or content
0. Exit

The previous granular operations are invoked contextually within these workflows, rather than exposed as a long top-level menu.

## Storage safeguards

Default maximum file size: 8 GiB. Minimum free-space reserve: 20 GiB. The planner subtracts already-present documents and reports local changed-file conflicts. Existing originals are not silently overwritten or removed.

Optional Linux utilities:
- `smartmontools` — read-only SMART health information;
- `poppler-utils` — PDF text extraction and page rendering;
- `tesseract-ocr` plus language packs — local OCR.

The core loader remains a single Python file and uses only the standard library.
