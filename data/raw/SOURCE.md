# Raw data source

- Dataset: CFPB Consumer Complaint Database — narratives archive (public domain)
- Archive page: https://www.consumerfinance.gov/foia-requests/foia-electronic-reading-room/cfpb-consumer-complaint-database-narratives-archive/
- Field docs: https://cfpb.github.io/api/ccdb/fields.html
- Files: the archive is split into 21 period zips (NOT cumulative), e.g. CCDB_Export_21_August_2026.zip
- URL pattern: https://files.consumerfinance.gov/f/documents/<file name>.zip
- Downloaded files: listed in `src/complaint_agent/pipeline/download_raw.sh` (13 period zips, Date received 2025-01-01 .. 2026-08-31; narratives end 2026-08-11); download date: 2026-10-17
- Checksums: SHA256SUMS in this folder (`shasum -a 256 *.zip > SHA256SUMS`; verify with `shasum -a 256 -c SHA256SUMS`)

Raw files in this folder are read-only and are NOT committed to git.
Anyone can reproduce the dataset by downloading the URL above and checking the SHA256.
