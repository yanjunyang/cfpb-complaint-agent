"""A scripted chat model for agent wiring tests: it returns the messages it was given, in order.

It tests the graph, the recorder and the trace file, never answer quality. No API key, no network,
no stores/: the RAG tool gets an in-memory Chroma with three hand-placed vectors and a fake embedder.

Three things to know (measured on langchain-core 1.7):
  * GenericFakeChatModel.bind_tools raises NotImplementedError, so the subclass returns itself.
  * A script that runs out raises StopIteration inside the model; the agent records that as a crash.
  * add_messages de-duplicates by message id: every scripted message needs its own tool-call id,
    and the same AIMessage object must not be yielded twice.
"""
import functools
import tempfile
from collections.abc import Iterable

import chromadb
import duckdb
import numpy as np
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from complaint_agent.agent.agent import RAG_TOOL, cfpb_Agent
from complaint_agent.pipeline.build_index import open_collection

SQL_TOOL = "sql_select_tool"
SUBMIT_TOOL = "structured_output_tool"


class FakeToolModel(GenericFakeChatModel):
    """`seen` keeps the message list of every call, so a test can check what a tool returned to the model."""
    seen: list = []

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, *args, **kwargs):
        self.seen.append(list(messages))
        return super()._generate(messages, *args, **kwargs)


def _unit(*xs) -> list[float]:
    v = np.asarray(xs, dtype=np.float32)
    return (v / np.linalg.norm(v)).tolist()


RAG_QUERY_VEC = _unit(1, 0, 0)
_META = dict(product="Credit card", issue="Trouble using your card", state="CA", date_received=20250310)
# (chunk_id, vector, metadata, text); cosine with RAG_QUERY_VEC in the comment. Texts are unique markers,
# so a test can assert that no narrative text reached the trace.
RAG_CHUNKS = [
    ("1_0", _unit(0.9, 0.1, 0), dict(complaint_id="1", company="ACME BANK", **_META), "TEXT-1-0 card locked abroad"),  # 0.99
    ("1_1", _unit(0.6, 0.8, 0), dict(complaint_id="1", company="ACME BANK", **_META), "TEXT-1-1 called them"),         # 0.60
    ("2_0", _unit(0.8, 0, 0.6), dict(complaint_id="2", company="ACME BANK", **_META), "TEXT-2-0 card declined"),       # 0.80
    ("3_0", _unit(1, 0, 0),     dict(complaint_id="3", company="OTHER BANK", **_META), "TEXT-3-0 other bank"),         # 1.00
]
RAG_VOCAB = {
    "company": frozenset({"ACME BANK", "OTHER BANK"}),
    "product": frozenset({"Credit card"}),
    "issue": frozenset({"Trouble using your card"}),
    "sub_issue": frozenset(),
    "state": frozenset({"CA"}),
}


class FakeEmbedder:
    def embed_query(self, text: str) -> np.ndarray:
        return np.asarray(RAG_QUERY_VEC, dtype=np.float32)


@functools.cache
def rag_collection():
    """RAG_CHUNKS in a throwaway Chroma, built once per test process and only read by the agent.

    Not EphemeralClient: its instances share one in-process store, and test_build_index puts other
    vectors under the same collection name."""
    col = open_collection(client=chromadb.PersistentClient(path=tempfile.mkdtemp(prefix="fake-chroma-")))
    col.add(ids=[c[0] for c in RAG_CHUNKS], embeddings=[c[1] for c in RAG_CHUNKS],
               metadatas=[c[2] for c in RAG_CHUNKS], documents=[c[3] for c in RAG_CHUNKS])
    return col


def sql_call(call_id: str, query: str = "SELECT 15.6 AS pct") -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": SQL_TOOL, "args": {"query": query}, "id": call_id}])


def submit(call_id: str, answer_value=15.6, cited_ids: list[str] | None = None) -> AIMessage:
    claim = {"text": "answer"} if cited_ids is None else {"text": "answer", "cited_ids": cited_ids}
    args = {"claims": [claim], "answer_value": answer_value}
    return AIMessage(content="", tool_calls=[{"name": SUBMIT_TOOL, "args": args, "id": call_id}])


def rag_call(call_id: str, query: str = "card locked while travelling abroad", **filters) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": RAG_TOOL, "args": {"query": query, **filters}, "id": call_id}])


def fake_agent(script: Iterable[AIMessage]) -> cfpb_Agent:
    """An agent on the scripted model, an empty in-memory DuckDB, a one-line SQL description, and the
    in-memory RAG collection with a fake embedder and RAG_VOCAB.

    The real description runs a schema check against the `complaints` table at start-up;
    `SELECT 15.6 AS pct` needs no table, so the tests never touch stores/.
    """
    return cfpb_Agent(
        model="fake-model",
        llm=FakeToolModel(messages=iter(script), seen=[]),
        con=duckdb.connect(),
        sql_description="Run one SELECT.",
        chroma_col=rag_collection(),
        embedder=FakeEmbedder(),
        vocab=RAG_VOCAB,
    )
