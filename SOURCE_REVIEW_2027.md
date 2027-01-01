# Source re-index review — 2027-01-01

## Summary

The runtime is a single-file Python 3.9+ collector (`loader.py`). The reviewed 58-entry 2027 source registry is embedded into that file, so the deployed loader has no external registry dependency. The Git repository retains this review document as development provenance.

The reviewed primary entry points are:

- DOJ Epstein Library and DOJ Disclosures. The library page says it was last updated **2026-12-11** and links to DOJ disclosures and House disclosures.
- DOJ Disclosures exposes **12 EFTA dataset index pages**, Court Records, FBI Investigative Holdings, FOIA and Prior DOJ Disclosures. Each dataset page is seeded independently so pagination can be crawled without spending the page budget on PDF URLs.
- FBI Vault's Jeffrey Epstein collection lists **Parts 01–22**.
- FBI Vault's Investigative Holdings review page currently lists at least **Part 17**.
- House Oversight's staff report published **2026-11-10**, plus the June 2026 transcript releases.
- DOJ OIP's FOIA Library has additional records posted in December 2026. The broad OIP index remains discovery-only because it is not a narrowly scoped Epstein-only collection.

## Re-index policy

1. Prefer primary government, congressional and court records. Secondary indexes remain discovery-only.
2. Crawl index and pagination pages; do not fetch PDF payloads as if they were HTML pages.
3. Record link metadata and HTTP preflight for every candidate.
4. A source with `auto_download=true` is only eligible for the explicit approval screen. It does **not** authorize unattended downloads.
5. Payload downloads are restricted to PDF, office/text, CSV, JSON and XML documents. Images, audio, video, ZIP/RAR/7z/tar and unknown binary payloads are not downloadable by this version.
6. Candidate approvals migrate to `false` for all pre-existing rows. Existing local files are not deleted or overwritten; run inventory and SHA-256 verification separately.
7. Respect source terms, rate limits, access controls and removal notices. Do not bypass authentication or source restrictions.

## Verified source references

- DOJ Epstein Library: https://www.justice.gov/epstein
- DOJ disclosures and dataset links: https://www.justice.gov/epstein/doj-disclosures
- Data Set 1: https://www.justice.gov/epstein/doj-disclosures/data-set-1-files
- Data Set 12: https://www.justice.gov/epstein/doj-disclosures/data-set-12-files
- FBI Jeffrey Epstein Vault: https://vault.fbi.gov/jeffrey-epstein/
- FBI Investigative Holdings review: https://vault.fbi.gov/records-regarding-the-review-of-the-investigative-holdings-related-to-jeffrey-epstein/records-regarding-the-review-of-the-investigative-holdings-related-to-jeffrey-epstein
- DOJ OIP FOIA Library: https://www.justice.gov/oip/available-documents-oip
- House Oversight 2026 staff report: https://oversight.house.gov/release/house-oversight-committee-releases-report-on-the-federal-governments-mishandling-of-epstein-and-maxwell-criminal-investigations/
- House Oversight Gates/Groff transcripts: https://oversight.house.gov/release/oversight-committee-releases-gates-and-groff-transcripts/
- House Oversight additional transcripts: https://oversight.house.gov/release/oversight-committee-releases-additional-epstein-investigation-transcripts/

## Not a coverage claim

The registry has been checked against the public index pages as of 2027-01-01. It has **not** yet been crawled end-to-end from the user's new disk, and therefore does not claim that all individual PDF links, court docket entries or external records have been enumerated. A successful HTTP probe is not proof that a file is relevant, complete, redacted or legally reusable.

## Reddit

The two Reddit megathread seeds remain metadata/discovery-only. Reddit's Responsible Builder Policy (updated 2026-12-16) says approval is required for programmatic access and restricts research data retention; the official Reddit for Researchers program is the research route. Do not add unauthorised scraping as a fallback.
