#!/usr/bin/env bash
# Download CFPB complaint-narrative archive zips (2025-01 .. 2026-08-14), record checksums, unzip.
# Each zip covers one period; the archive is NOT cumulative.
# Source: https://www.consumerfinance.gov/foia-requests/foia-electronic-reading-room/cfpb-consumer-complaint-database-narratives-archive/
# Usage (from repo root):  bash src/complaint_agent/pipeline/download_raw.sh
set -euo pipefail

BASE=https://files.consumerfinance.gov/f/documents
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
RAW="$ROOT/data/raw"
INTERIM="$ROOT/data/interim"

FILES=(
  # 2025
  CCDB_Export_9_January_2025_through_February_2025
  CCDB_Export_10_March_2025_through_April_2025
  CCDB_Export_11_May_2025_through_June_2025
  CCDB_Export_12_July_2025_through_August_2025
  CCDB_Export_13_September_2025_through_October_2025
  CCDB_Export_14_November_2025_through_December_2025
  # 2026 (archive ends 2026-08-14)
  CCDB_Export_15_January_2026_through_February_2026
  CCDB_Export_16_March_2026
  CCDB_Export_17_April_2026
  CCDB_Export_18_May_2026
  CCDB_Export_19_June_2026
  CCDB_Export_20_July_2026
  CCDB_Export_21_August_2026
)

mkdir -p "$RAW" "$INTERIM"
cd "$RAW"
for f in "${FILES[@]}"; do
  if [[ -f "$f.zip" ]]; then
    echo "skip  $f.zip (already downloaded)"
  else
    echo "get   $f.zip"
    curl -fL --retry 3 -o "$f.zip.part" "$BASE/$f.zip" && mv "$f.zip.part" "$f.zip"
  fi
done

shasum -a 256 *.zip > SHA256SUMS
echo "wrote $RAW/SHA256SUMS"

for z in *.zip; do
  d="$INTERIM/${z%.zip}"
  if [[ -d "$d" ]]; then echo "skip  unzip $z"; else unzip -q "$z" -d "$d" && echo "unzip $z"; fi
done
ls -lh "$RAW"/*.zip
