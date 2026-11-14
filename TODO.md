# TODO — small code fixes

Small, optional clean-ups (moved from the project plan on 2026-11-12; each one checked against the code that day).

- [ ] `src/complaint_agent/eval/grade_statistic.py`: blank lines 171, 174, 177, 180, 183, 186 contain trailing whitespace; rename `trace_sql_status` to `diag` (it holds the diagnostics dict, not just SQL status).
- [ ] `src/complaint_agent/eval/trace_schema.py` line 63: the `truncated` comment says "LIMIT n+1"; the SQL tool actually uses `fetchmany(n+1)`.
- [ ] `src/complaint_agent/tools/sql_tool.py`: `import threading` / `import time` sit after `from typing import Any`; sort the stdlib import block.
- [ ] (optional) `src/complaint_agent/pipeline/build_tables.py` `clean_narrative()`: `R6_1` (literal `\n` -> newline) runs after `SEPARATE`; the result is correct only because `R6_3` cleans up afterwards. Moving `R6_1` to the start makes the order self-explaining.
- [ ] (optional) `.gitignore`: `data/processed/complaints.parquet` is redundant after `data/processed/*`.
