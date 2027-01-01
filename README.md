# EPSTEIN ARCHIVE — Smart Loader

A single-file, local-first manager for a public-record archive. The executable is **loader.py**; the complete 2027 source registry is embedded in that file. The SQLite database, manifests, logs, staging area and all archived files are stored only beneath **EPSTEIN/**.

## Required layout on the archive partition

Place `loader.py` directly in the root of the mounted partition:

```text
<mounted-partition>/
├── loader.py
└── EPSTEIN/                 # created automatically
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

The loader checks that its own directory is the root of a mounted partition. It refuses to silently switch to a home directory or another disk. On Linux it reads mount information and read/write status. If the script is on the system root filesystem, it asks for an explicit confirmation.

## Requirements

- Python 3.9+ (standard library only for core functions).
- Optional: `smartmontools` for SMART diagnostics.
- Optional: Poppler utilities (`pdftotext`, `pdfinfo`, `pdftoppm`) for PDF text extraction and explicitly enabled, bounded OCR.
- Optional: Tesseract OCR, with `eng` and/or `rus` language data.

No Ollama, cloud API, external Python package, separate source registry or separate search server is required.

## Run

```bash
python3 loader.py
```

The program automatically creates missing folders and initialises/migrates SQLite inside `EPSTEIN/`. Before the main menu it:

1. Identifies the partition and reports capacity, used/free bytes, filesystem and mount state.
2. Checks SQLite integrity and the archive layout.
3. Performs a metadata-based incremental inventory.
4. Hashes newly discovered or changed files and records prior hashes in version history.
5. Recommends the first full inventory, periodic full SHA-256 verification and source re-index when due.
6. Remembers accepted/declined recommendations for an unchanged context.
7. Preserves interrupted `.part` downloads for later resume.

Expensive work is proposed with a reason and an estimate. Clear, reversible housekeeping (such as creating required directories) runs without prompting. No file is automatically deleted.

## Main menu

- **1. Synchronization** — check source availability, crawl public index pages, discover document links, preflight, review approvals, calculate net download size and download approved items.
- **2. Archive check** — back up SQLite, reconcile the file tree, optionally recalculate all SHA-256 values, report missing/changed files and duplicates, and offer recovery of only the explicitly approved affected documents.
- **3. Search by files or content** — find by path/name/URL/hash, or search the already indexed text via SQLite FTS5 (with LIKE fallback). Searching never starts a full index job.

Content indexing is resumable: each file result is committed immediately to SQLite, including unsupported/failed extraction outcomes. The loader processes at most 50 files or 2 minutes per normal batch, then can be resumed from the search menu. OCR is opt-in, limited to the first 3 pages of each PDF, and is processed one file per batch. Existing text-index rows are migrated into the checkpoint table; an incomplete FTS5 table is rebuilt from saved text on startup.
- **0. Exit** — commit SQLite and close the process lock safely.

## Smart inventory

The archive index records relative path, size, SHA-256, modification time, inode/device, first-seen time, source URL and verification state. Unchanged file signatures skip a full content read during routine inventory. Changed/new files are hashed immediately. Full verification forces SHA-256 recomputation for every indexed archive file.

The following states are kept distinct: discovered, verified, changed, missing and superseded. Previous hashes are preserved in `file_versions`; changed originals are not overwritten. A deep re-hash does not erase the `CHANGED` state.

Control directories (`00_ADMIN`, `06_DATABASE`, `07_MANIFESTS`, `08_MONITORING`, `09_LOGS`, `99_STAGING`) are deliberately excluded from content inventory so the database and its own reports do not recursively index themselves.

## Smart recommendations and decisions

Every recommendation records the context, time, decision and result. A refusal for an unchanged context is not repeated on every startup. A materially changed archive or a newly stale source index can trigger a new recommendation. The user can always run synchronization, archive check or search manually.

The program never silently:
- overwrites or deletes an archived original;
- downloads a document without source/file approval;
- repairs a filesystem or changes partition formatting;
- bypasses authentication, access controls or source rate limits.

## Download safeguards

- Maximum single file: 8 GiB (`EPSTEIN_MAX_FILE_BYTES`).
- Minimum free-space reserve: 20 GiB (`EPSTEIN_MIN_FREE_SPACE_BYTES`).
- The net download plan subtracts files already present at their recorded paths.
- A remote file whose advertised size changes is treated as a possible new version, not as local corruption.
- Missing or changed local files and remote updates require a recovery recommendation and explicit approval.
- Recovered copies are stored as separate versions; prior copies are retained and marked superseded where appropriate.
- File names are collision-safe, so a second retrieval cannot silently overwrite an earlier download.
- Downloads are checked by HTTP content type and file signature before being admitted to the permanent archive; rejected payloads go to quarantine.
- Only PDF, Office, text, CSV, JSON and XML payloads are eligible. Image/audio/video/compressed archives and unknown binary content are blocked.

## Source registry

The reviewed 58-entry 2027 source registry is embedded into `loader.py`. The standalone runtime file does not need `sources_2027.json`. See [SOURCE_REVIEW_2027.md](SOURCE_REVIEW_2027.md) for provenance and coverage limitations.

## Tests

```bash
python -m py_compile loader.py
python -m unittest discover -s tests -v
```

GitHub Actions runs compile and unit tests. CI does not substitute for the first live crawl from the user's mounted disk.

## Scope

The source registry is a reviewed starting set, not a claim that every document has been enumerated. The loader only accesses publicly available endpoints and does not circumvent logins, paywalls, source restrictions or access controls. Reddit programmatic access remains outside this loader unless separately authorised.
