"""A scripted chat model for agent wiring tests: it returns the messages it was given, in order.

It tests the graph, the recorder and the trace file, never answer quality. No API key, no network.

Three things to know (measured on langchain-core 1.7):
  * GenericFakeChatModel.bind_tools raises NotImplementedError, so the subclass returns itself.
  * A script that runs out raises StopIteration inside the model; the agent records that as a crash.
  * add_messages de-duplicates by message id: every scripted message needs its own tool-call id,
    and the same AIMessage object must not be yielded twice.
"""
from collections.abc import Iterable

import duckdb
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from complaint_agent.agent.agent import cfpb_Agent

SQL_TOOL = "sql_select_tool"
SUBMIT_TOOL = "structured_output_tool"


class FakeToolModel(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def sql_call(call_id: str, query: str = "SELECT 15.6 AS pct") -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": SQL_TOOL, "args": {"query": query}, "id": call_id}])


def submit(call_id: str, answer_value=15.6) -> AIMessage:
    args = {"claims": [{"text": "answer"}], "answer_value": answer_value}
    return AIMessage(content="", tool_calls=[{"name": SUBMIT_TOOL, "args": args, "id": call_id}])


def fake_agent(script: Iterable[AIMessage]) -> cfpb_Agent:
    """An agent on the scripted model, an empty in-memory DuckDB and a one-line tool description.

    The real description runs a schema check against the `complaints` table at start-up;
    `SELECT 15.6 AS pct` needs no table, so the tests never touch stores/.
    """
    return cfpb_Agent(
        model="fake-model",
        llm=FakeToolModel(messages=iter(script)),
        con=duckdb.connect(),
        sql_description="Run one SELECT.",
    )
