# 1 TB archive disk and v1.1 upgrade

## Set the archive location

The loader reads `EPSTEIN_ARCHIVE_ROOT` as its default archive path. Use the actual mount point of the new drive; do not guess a device such as `/dev/sdb1`.

On Linux:

```bash
lsblk -f
sudo mkdir -p /mnt/epstein-archive
```

Mount the partition by UUID using the filesystem type shown by `lsblk -f`. Example for an ext4 partition:

```bash
sudo mount UUID=<YOUR-UUID> /mnt/epstein-archive
sudo chown "$USER:$USER" /mnt/epstein-archive
```

After confirming the mount, configure a persistent mount in `/etc/fstab` with that UUID and the correct filesystem type. Keep the database, raw files and staging folder on the same mounted archive volume so that temporary-file renames remain atomic.

Set the path for the shell session:

```bash
export EPSTEIN_ARCHIVE_ROOT=/mnt/epstein-archive
```

To persist it, put that export in `~/.profile` or the shell profile.

## Safe capacity limits

Defaults in v1.1:

- Maximum single file: 8 GiB (`EPSTEIN_MAX_FILE_BYTES`).
- Minimum free-space reserve: 20 GiB (`EPSTEIN_MIN_FREE_SPACE_BYTES`).
- Adjust only after confirming filesystem capacity and the expected source file sizes.

For a 1 TB drive, the OS will usually show less than 1,000 GB of usable space. Keep free-space reserve for SQLite WAL, manifests, staging and future updates.

## Upgrade steps

1. Stop any running v1.0 loader.
2. Back up the current archive directory and especially `06_DATABASE/archive.sqlite`.
3. Pull this branch or review the PR.
4. Put `sources_2027.json` beside `loader.py`.
5. Run the loader and choose the new mount point (or press Enter after setting `EPSTEIN_ARCHIVE_ROOT`).
6. Run **Verify existing archive**. This inventories and SHA-256 verifies files; it does not delete them.
7. Run **Discovery + preflight** to refresh source status and candidate links.
8. Use **Review/approve document downloads**. Approval is source-by-source; the program lists eligible text/document files and estimated size before asking.
9. Download only approved candidates.

## What v1.1 does not download

Payload downloads are limited to PDF, office/text, CSV, JSON and XML formats. Images, audio, video, compressed archives and unknown binary formats remain excluded. This is deliberate: the project is for public-record text/documents, not for bulk acquisition of sensitive intimate media. Suspected illegal material remains blocked for manual review.

A source marked `auto_download=false` is discovery-only. To make a narrowly scoped source eligible, review its terms and change that source entry explicitly in `sources_2027.json`; then restart the loader and approve its documents from menu option 8.
