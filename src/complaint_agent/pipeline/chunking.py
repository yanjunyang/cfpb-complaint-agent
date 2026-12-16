"""Split a narrative into token windows: the one chunking rule of the project (design §3).

Every retriever (Chroma vectors now, BM25 later, any chunking comparison) calls this function, so all of
them see the same chunks. Windows are cut on the embedding model's tokens: at most `max_tokens` tokens
(510, leaving room for [CLS] and [SEP] in the model's 512), consecutive windows overlap by `overlap`
tokens, and the last window ends at the last token. Reproduces the pooling stack: 156,205 chunks from
134,734 narratives, 88.1% single-chunk, longest 18 (checked 2026-12-16).
"""

from __future__ import annotations

from dataclasses import dataclass

MAX_TOKENS = 510
OVERLAP = 64


@dataclass(frozen=True)
class Window:
    token_ids: list[int]    # no special tokens
    text: str               # the slice of the narrative these tokens came from


def chunk_id(complaint_id: str, n: int) -> str:
    return f"{complaint_id}_{n}"


def window_starts(n_tokens: int, max_tokens: int = MAX_TOKENS, overlap: int = OVERLAP) -> list[int]:
    """Start positions of the windows over n_tokens tokens."""
    if not 0 <= overlap < max_tokens:
        raise ValueError(f"need 0 <= overlap < max_tokens, got overlap={overlap}, max_tokens={max_tokens}")
    if n_tokens == 0:
        return []
    starts, step = [0], max_tokens - overlap
    while starts[-1] + max_tokens < n_tokens:
        starts.append(starts[-1] + step)
    return starts


def chunk_narrative(text: str | None, tokenizer, max_tokens: int = MAX_TOKENS,
                    overlap: int = OVERLAP) -> list[Window]:
    """`tokenizer` is a `tokenizers.Tokenizer` with truncation and padding off. Empty text gives []."""
    if not text:
        return []
    enc = tokenizer.encode(text, add_special_tokens=False)
    ids, offsets = enc.ids, enc.offsets
    out = []
    for s in window_starts(len(ids), max_tokens, overlap):
        e = min(s + max_tokens, len(ids))
        out.append(Window(token_ids=list(ids[s:e]), text=text[offsets[s][0]:offsets[e - 1][1]]))
    return out
