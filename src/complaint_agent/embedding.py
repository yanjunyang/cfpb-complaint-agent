"""The project's one embedding model: BAAI/bge-small-en-v1.5, run with onnxruntime on CPU (design §3).

Same model, export and pooling as the temporary stack that built the layer-2 pools (2026-11-16), so the
RAG tool's vector retrieval is the retriever those pools were built with:
- fp32 ONNX export from the Hugging Face repo Xenova/bge-small-en-v1.5 at a pinned revision; files are
  checked against SHA-256 before use (the November copy came from an npm tarball with the same hash);
- 384 dimensions, CLS pooling, L2-normalised; the model's query prefix on queries only.

Weights live in stores/models/ (not in git, rebuildable). Documents are embedded from token ids that the
chunker produced, so the tokens counted when chunking are exactly the tokens the model sees.
"""

from __future__ import annotations

import hashlib
import os
import urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
MODEL_DIR = ROOT / "stores" / "models" / "bge-small-en-v1.5"
REPO = "Xenova/bge-small-en-v1.5"
REVISION = "ea104dacec62c0de699686887e3f920caeb4f3e3"
FILES = {   # path in the repo -> SHA-256
    "onnx/model.onnx": "828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35",
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
}
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
MAX_INPUT_TOKENS = 512          # model limit, special tokens included
DIM = 384


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def model_problems(model_dir: Path = MODEL_DIR) -> list[str]:
    """Missing files or hash mismatches; empty list means the model is usable."""
    out = []
    for rel, sha in FILES.items():
        p = model_dir / rel
        if not p.exists():
            out.append(f"missing {p}")
        elif _sha256(p) != sha:
            out.append(f"SHA-256 mismatch for {p}")
    return out


def ensure_model(model_dir: Path = MODEL_DIR) -> None:
    """Download the pinned files if absent, then verify every hash. Raises on any mismatch."""
    for rel, sha in FILES.items():
        dest = model_dir / rel
        if dest.exists() and _sha256(dest) == sha:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://huggingface.co/{REPO}/resolve/{REVISION}/{rel}"
        tmp = dest.with_suffix(dest.suffix + ".part")
        print(f"downloading {url}")
        urllib.request.urlretrieve(url, tmp)
        got = _sha256(tmp)
        if got != sha:
            tmp.unlink()
            raise RuntimeError(f"{rel}: SHA-256 {got} != expected {sha}; not using it")
        os.replace(tmp, dest)
    problems = model_problems(model_dir)
    if problems:
        raise RuntimeError("; ".join(problems))


class BgeEmbedder:
    """Embeds chunk token windows and queries. Construct once and reuse (loading takes about a second)."""

    def __init__(self, model_dir: Path = MODEL_DIR):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        problems = model_problems(model_dir)
        if problems:
            raise RuntimeError("embedding model not ready: " + "; ".join(problems)
                               + " (run ensure_model() or build_index.py first)")
        self.tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self.tokenizer.no_truncation()      # windows are cut by the chunker, never silently by the tokenizer
        self.tokenizer.no_padding()
        self.cls_id = self.tokenizer.token_to_id("[CLS]")
        self.sep_id = self.tokenizer.token_to_id("[SEP]")
        self.pad_id = self.tokenizer.token_to_id("[PAD]")
        self.session = ort.InferenceSession(str(model_dir / "onnx" / "model.onnx"),
                                            providers=["CPUExecutionProvider"])

    def _run(self, seqs: list[list[int]]) -> np.ndarray:
        """seqs already include [CLS] ... [SEP]. Returns L2-normalised CLS vectors, float32 (n, 384)."""
        width = max(len(s) for s in seqs)
        if width > MAX_INPUT_TOKENS:
            raise ValueError(f"sequence of {width} tokens exceeds the model limit {MAX_INPUT_TOKENS}")
        ids = np.full((len(seqs), width), self.pad_id, dtype=np.int64)
        mask = np.zeros((len(seqs), width), dtype=np.int64)
        for i, s in enumerate(seqs):
            ids[i, :len(s)] = s
            mask[i, :len(s)] = 1
        hidden = self.session.run(["last_hidden_state"], {
            "input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)})[0]
        cls = hidden[:, 0, :]
        return (cls / np.linalg.norm(cls, axis=1, keepdims=True)).astype(np.float32)

    def embed_windows(self, windows: list[list[int]]) -> np.ndarray:
        """Document side: token ids without special tokens (from chunk_narrative), no prefix."""
        if not windows:
            return np.zeros((0, DIM), dtype=np.float32)
        return self._run([[self.cls_id, *w, self.sep_id] for w in windows])

    def embed_query(self, text: str) -> np.ndarray:
        """Query side: the model's retrieval prefix, truncated to the model limit. Returns (384,)."""
        ids = self.tokenizer.encode(QUERY_PREFIX + text, add_special_tokens=False).ids
        ids = ids[: MAX_INPUT_TOKENS - 2]
        return self._run([[self.cls_id, *ids, self.sep_id]])[0]
