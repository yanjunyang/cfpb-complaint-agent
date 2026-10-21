# testset/

| File | What it is |
|---|---|
| `candidates.jsonl` | Questions being written. One JSON object per line. |
| `questions.jsonl` | Frozen set, generated from accepted candidates *(after freeze)*. |
| `split.json` | Frozen random split: tuning vs blind IDs *(after freeze)*. |
| `CHANGELOG.md` | Post-freeze fixes to objective errors only: what changed, why, which run found it *(after freeze)*. |

**The schema lives in code:** `src/complaint_agent/eval/testset_schema.py` defines every field, the allowed values for `type` / `composite_pattern` / `difficulty_tags`, and which audience reads each field. Field docs are not copied here, so they cannot go out of date:

```bash
uv run python src/complaint_agent/eval/testset_schema.py --describe              # field reference
uv run python src/complaint_agent/eval/testset_schema.py testset/candidates.jsonl  # validate
```

**Who sees what**
- **agent**: `question` and `context_turns` only (`agent_view()` enforces this).
- **grader**: gold fields, read by the scoring code.
- **labeller**: `relevance_criterion`, used for pooling and for any later relevance judge.
- **report** / **author**: breakdowns and notes.

**Rules enforced by the validator:**
- Unknown fields are rejected.
- Narrative steps must end by 2026-06-30.
- A `not_found` refusal must have its whole scope read and no relevant IDs.
- A relevant ID cannot also be a distractor.
- Ratio questions must state the denominator and the decimals.
- Composite patterns other than `sql_to_rag` fail until their fields are defined. This is deliberate: the schema grows when the first real question of a pattern needs it.
