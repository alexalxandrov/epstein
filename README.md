# Epstein public-record archive loader

A local-first Python collector for publicly released text and document records. The current branch prepares the loader for a dedicated archive disk and a reviewed 2027 source index.

## Current version

- Loader: **1.1.0**
- Source registry: `sources_2027.json` (**58** seeds)
- Storage: local filesystem + SQLite
- File integrity: SHA-256
- Downloads: resumable, with explicit source-level approval
- Payload scope: PDF, Office, text, CSV, JSON, XML
- Excluded payloads: images, audio, video, compressed archives and unknown binary files

## Quick start (Linux)

Install Python 3.9+ and clone the repository:

```bash
git clone https://github.com/alexalxandrov/epstein.git
cd epstein
```

Identify the new disk and its mount point before configuring the archive path:

```bash
lsblk -f
```

Mount it using its filesystem UUID and type. Example only (replace the UUID and filesystem type with the values reported by `lsblk -f`):

```bash
sudo mkdir -p /mnt/epstein-archive
sudo mount UUID=<YOUR-UUID> /mnt/epstein-archive
sudo chown "$USER:$USER" /mnt/epstein-archive
export EPSTEIN_ARCHIVE_ROOT=/mnt/epstein-archive
```

Create a virtual environment and run the loader:

```bash
python3 -m venv .venv
source .venv/bin/activate
python loader.py
```

At first run, enter the archive mount point if it is not already configured in `EPSTEIN_ARCHIVE_ROOT`.

## First migration / existing archive

1. Stop any currently running loader process.
2. Back up the existing archive and `06_DATABASE/archive.sqlite`.
3. Start this version with the new archive root.
4. Select **Verify existing archive** to inventory files and compare SHA-256 checksums.
5. Select **Discovery + preflight** to refresh source availability and discover new document links.
6. Open **Review/approve document downloads** (menu option 8). The loader groups eligible document links by source and shows known size before asking for approval.
7. Approve only the listed candidate IDs for individual files, or explicitly approve all eligible documents from the chosen source.
8. Start downloads only after reviewing the source, file names, URLs and estimated storage use.

The migration adds `download_approved=0` to pre-existing candidates. Existing downloaded files are preserved. Existing pending URLs are not automatically re-downloaded.

## Storage limits

Defaults:

- Maximum individual file size: **8 GiB** (`EPSTEIN_MAX_FILE_BYTES`)
- Minimum free space reserve: **20 GiB** (`EPSTEIN_MIN_FREE_SPACE_BYTES`)

These limits can be overridden through environment variables after assessing the actual disk and archive profile. Keep adequate space for the database, WAL files, staging, manifests and future re-indexes.

## Source registry

Edit `sources_2027.json` to review names, URLs, trust levels and download eligibility. Each source entry includes a note and review date.

- `auto_download=true`: the source may appear in the explicit approval screen.
- Approval can be granted to selected candidate IDs one by one, or to all eligible documents in one reviewed source batch.
- `auto_download=false`: discovery/preflight only.
- No source is downloaded merely because a link was found.
- Sources with unclear relevance, broad search portals and third-party indexes default to discovery-only.

See [SOURCE_REVIEW_2027.md](SOURCE_REVIEW_2027.md) for the seed inventory and review notes.

## Safety and limits

- Follow the website's access rules, rate limits, copyright/licensing rules, and removal notices.
- The DOJ library itself warns that inadvertently sensitive or non-public personal information may appear in posted records. Report such material to DOJ and do not redistribute it.
- The loader excludes image, video, audio, compressed archive and unknown binary payloads. It does not attempt to acquire intimate media or suspected illegal sexual material.
- Reddit is not scraped by this loader. Programmatic Reddit access requires approval and research use must follow the Reddit for Researchers pathway and applicable retention/removal rules.
- A URL probe does not prove a record's authenticity, completeness, relevance or evidentiary meaning. Preserve provenance and corroborate claims against primary records.

## Testing

```bash
python -m py_compile loader.py
python -m unittest discover -s tests -v
```

CI runs these checks on pushes to the maintenance branch and pull requests.

## Current limitations

The 58 entries are a reviewed starting index, not a complete inventory of every document. Dynamic websites, JavaScript-only catalogues, authenticated case systems and external providers may need dedicated API adapters or manual export. The first complete crawl must run on the user's mounted disk; no full live corpus crawl has been performed from the GitHub editing environment.
