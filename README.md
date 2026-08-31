# AMC SSD Crawler v3

A defensive, parallel crawler for Scheme Summary Documents (SSD) from official AMC websites, using an AMFI AMC/scheme master list.

## Main improvements in v3
- Format-aware scheme extraction for PDF, XML, XLS and XLSX.
- Validation states: `VALIDATED`, `PARTIAL`, `INCONCLUSIVE`, `INVALID`.
- Missing/extra scheme claims are emitted only when parsing is authoritative.
- Playwright fallback runs when static discovery does not produce a validated SSD, not only when zero URLs are found.
- Removed the accidental `or True` candidate filter; candidates are scored.
- Shared HTTP session, global and per-domain concurrency limits, bounded queues, retries/backoff.
- Streaming downloads with hard byte limits before the file is accepted.
- Content-addressed SHA-256 storage prevents filename collisions and stale overwrite problems.
- Safe ZIP inspection: traversal checks, encryption flagging, member/count/total-size/compression-ratio limits, controlled nested ZIP depth, and explicit empty/unsupported ZIP status.
- XML parsing disables network access, DTD loading and entity resolution.
- Discovery errors are retained instead of silently discarded.
- Deterministic audit ordering and explicit normalization-collision report.
- Config validation, run manifest, packaging metadata and tests.

## Install
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
```

## AMFI discovery
```powershell
python -m amc_ssd_crawler.cli --discover-amfi --output output
```
This writes `data/amfi_amc_schemes.csv`. AMFI discovery remains best-effort because the live page can change.

## Crawl
Provide official AMC website mappings in `config.json` (`official_websites`) or in the master CSV if supported by your input.
```powershell
python -m amc_ssd_crawler.cli --amfi-csv data/amfi_amc_schemes.csv --config config.json --output output
```

## Reports
- `01_amc_summary.csv` — simple AMC-level result and format availability.
- `02_scheme_differences.csv` — only authoritative missing/extra differences.
- `03_ssd_files.csv` — every file, hash, source and validation state.
- `04_errors.csv` — crawl/download/browser/robots diagnostics.
- `05_name_collisions.csv` — scheme names that collapse to the same normalized key.
- `run_manifest.json` — run-level report manifest.

## Important audit rule
A scheme is **not** reported as missing when the SSD parser is `PARTIAL` or `INCONCLUSIVE`. This avoids false missing-scheme claims caused by incomplete extraction.

## Tests
```powershell
pytest -q
```
