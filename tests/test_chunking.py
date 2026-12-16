"""Tests for pipeline/chunking.py: the one chunking rule every retriever uses (design §3).

A tiny word-level tokenizer stands in for bge's WordPiece, so windows can be checked by hand; the
real-tokenizer reproduction (156,205 chunks) is checked by build_index.py, not here.
"""
import pytest
from tokenizers import Tokenizer, models, pre_tokenizers

from complaint_agent.pipeline.chunking import MAX_TOKENS, OVERLAP, chunk_id, chunk_narrative, window_starts


@pytest.fixture
def tok():
    vocab = {"[UNK]": 0, **{f"w{i}": i + 1 for i in range(2000)}}
    t = Tokenizer(models.WordLevel(vocab, unk_token="[UNK]"))
    t.pre_tokenizer = pre_tokenizers.WhitespaceSplit()
    return t


def words(n):
    return " ".join(f"w{i}" for i in range(n))


def test_defaults_fit_the_model():
    assert (MAX_TOKENS, OVERLAP) == (510, 64)     # 510 + [CLS] + [SEP] = bge's 512


@pytest.mark.parametrize("n, starts", [
    (0, []), (1, [0]), (10, [0]), (11, [0, 7]), (17, [0, 7]), (18, [0, 7, 14]),
])
def test_window_starts(n, starts):
    assert window_starts(n, max_tokens=10, overlap=3) == starts


def test_bad_overlap_rejected():
    with pytest.raises(ValueError):
        window_starts(100, max_tokens=10, overlap=10)


def test_empty_text_gives_no_chunks(tok):
    assert chunk_narrative(None, tok) == [] and chunk_narrative("", tok) == []


def test_short_text_is_one_window_with_the_whole_text(tok):
    text = words(8)
    (w,) = chunk_narrative(text, tok, max_tokens=10, overlap=3)
    assert w.text == text and len(w.token_ids) == 8


def test_long_text_windows_overlap_and_cover_the_end(tok):
    text = words(25)
    ws = chunk_narrative(text, tok, max_tokens=10, overlap=3)
    assert [len(w.token_ids) for w in ws] == [10, 10, 10, 4]
    for a, b in zip(ws, ws[1:]):
        assert a.token_ids[-3:] == b.token_ids[:3]          # 3-token overlap
    assert ws[-1].text.endswith("w24") and ws[0].text.startswith("w0")
    assert ws[1].text == " ".join(f"w{i}" for i in range(7, 17))   # text is the slice the tokens came from


def test_chunk_id():
    assert chunk_id("18512845", 0) == "18512845_0"
