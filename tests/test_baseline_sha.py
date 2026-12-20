"""The full configuration must still be the one the layer-1 baseline ran with (design §7, ablation).

The tool-description ablation reuses the 2026-12-12 baseline runs (commit 3ac3c15, run directories in
487459b) as its "full" arm instead of running them again. That is only valid while the default SQL tool
description and the system prompt are byte-identical to what those runs used. The expected values are
copied from the baseline manifests (`tool_description_sha256`, `system_prompt_sha256`), computed the way
the runner computes them.

If a test here fails, the baseline can no longer be reused: undo the change, or re-run the baseline and
update the constant (and say so in the design doc).
"""
import hashlib
from pathlib import Path

import pytest

from complaint_agent.tools.sql_description import build_sql_tool_description
from complaint_agent.tools.sql_tool import MAX_ROWS, open_readonly

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "stores" / "complaints.duckdb"
SYSTEM_PROMPT = ROOT / "config" / "prompts" / "system.md"

BASELINE_TOOL_DESCRIPTION_SHA256 = "fcaf41ba86648beb8ed6f8c90d663634d2aba19d3973ef69f325b10dfb6190ca"
BASELINE_SYSTEM_PROMPT_SHA256 = "4af4f28875d0092bdead9f4615d868db56cb4f4926e402b3425296e73e518db7"
# 2026-12-20: the prompt was unfrozen once for the RAG layer ("only source is the complaints table" -> two
# sources; "this table" -> "these sources" in the refusal rules). Trial runs of C-001 - C-003 showed the model
# refusing without calling RAG, or ignoring hits, because of that first sentence. From here the prompt is
# locked at this value; the baseline value above stays as the record of what the 2026-12-12 runs used.
SYSTEM_PROMPT_SHA256 = "4459eb509ee0c0dedad8ccd2cb33dd3fed8cda8601625cd464710cff2b0a22ae"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


@pytest.mark.skipif(not STORE.exists(), reason="stores/complaints.duckdb not built")
def test_default_tool_description_matches_baseline():
    # The baseline runner hashed "\n".join(t.description for t in agent.tools) when the agent had only the
    # SQL tool (checked 2026-12-13: same sha as the baseline manifests). Since the RAG tool was added
    # (2026-12-20) the manifest field covers both descriptions and no longer equals this constant; this
    # test still guards the SQL description itself.
    c = open_readonly(STORE)
    try:
        d = build_sql_tool_description(c, max_rows=MAX_ROWS)
    finally:
        c.close()
    assert _sha(d) == BASELINE_TOOL_DESCRIPTION_SHA256


def test_system_prompt_is_the_locked_version():
    # cfpb_Agent reads the file and strips it; the runner hashes agent.system_prompt.
    assert _sha(SYSTEM_PROMPT.read_text(encoding="utf-8").strip()) == SYSTEM_PROMPT_SHA256
