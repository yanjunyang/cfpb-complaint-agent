from typing import Annotated, Any
from typing_extensions import TypedDict
from datetime import datetime
import time
import json
import duckdb
from dotenv import load_dotenv
from langgraph.graph.message import add_messages
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage, BaseMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, START, END

from langchain_core.tools import BaseTool, StructuredTool, InjectedToolArg, tool
from langchain_core.runnables import RunnableConfig
from complaint_agent.tools.sql_tool import MAX_ROWS, run_sql, open_readonly
from complaint_agent.tools import sql_tool
from complaint_agent.tools.sql_description import build_sql_tool_description
from complaint_agent.tools import rag_tool
from complaint_agent.tools.rag_tool import RagArgs, load_vocab
from complaint_agent.tools.rag_description import RAG_DESCRIPTION
from langgraph.prebuilt import ToolNode

from pathlib import Path
from complaint_agent.eval.trace_schema import FinalOutput, ReasoningEffort, SqlStep, RagStep, LlmStep, TraceRecord, Step

import pydantic

load_dotenv()

# Set database connection
ROOT = Path(__file__).resolve().parents[3]
STORE = ROOT / "stores" / "complaints.duckdb"
# Rules for answering and refusing. Read once at construction; the runner records its sha256.
SYSTEM_PROMPT = ROOT / "config" / "prompts" / "system.md"

# Build SQL tool
def build_sql_tool(con, sql_description: str | None = None) -> BaseTool:
    if sql_description is None:
        description = build_sql_tool_description(con=con, max_rows=MAX_ROWS)
    else: # Fake description for testing
        description = sql_description


    @tool("sql_select_tool", description=description)
    def sql_select_tool(query: str, config: Annotated[RunnableConfig, InjectedToolArg],) -> str:
        """Run one SELECT against the complaints table."""
        # ToolNode runs the SQL calls of one turn in parallel threads. A DuckDB result is lazy and
        # belongs to its connection, so a shared `con` lets one call close another's unfinished
        # result. A cursor is a separate connection on the same database (same read-only settings).
        cur = con.cursor()
        try:
            sql_result = run_sql(cur, query)
        finally:
            cur.close()
        sql_step = sql_result.to_step(query)
        config["configurable"]["recorder"].add_sql_step(sql_step)
        return sql_tool.format_for_llm(sql_result)

    return sql_select_tool


RAG_TOOL = "rag_search_tool"


def build_rag_tool(col, embedder, vocab: dict[str, frozenset[str]]) -> BaseTool:
    """The RAG tool the model calls (design §3 "接入 agent"). Written by YJ; spec: tests/test_agent_fake.py
    test_rag_run_*. `col`, `embedder`, `vocab` are built once in cfpb_Agent.__init__ and shared by all calls.

    What it must do, mirroring build_sql_tool:
      * name RAG_TOOL, description RAG_DESCRIPTION, args_schema RagArgs (the model sees RagArgs' field
        descriptions as the parameter schema);
      * one call: RagArgs -> rag_tool.search(col, embedder, args, vocab) -> RagResult;
      * trace: config["configurable"]["recorder"].add_rag_step(result.to_step(args));
      * return rag_tool.format_for_llm(result) (ids, company, product, text; no score, no n_eligible).

    Things to decide while writing (they are not settled in the design):
      * With args_schema=RagArgs the tool function receives the fields as keyword arguments, plus `config`
        (annotate it Annotated[RunnableConfig, InjectedToolArg], as in sql_select_tool). Rebuild RagArgs from
        the kwargs; RagArgs.filters() and to_step(args) need the model, not a dict.
      * A call whose arguments fail RagArgs validation (k = 50, bad date) never reaches the function:
        ToolNode returns the validation error to the model and no RagStep is written. Same as SQL today
        (`query: str` practically never fails). Accept, or record it?
    """
    description = RAG_DESCRIPTION

    @tool("rag_search_tool", description=description, args_schema=RagArgs)
    def rag_search_tool(config: Annotated[RunnableConfig, InjectedToolArg], **kwargs) -> str:
        args = RagArgs(**kwargs)
        result = rag_tool.search(col, embedder, args, vocab)
        rag_step = result.to_step(args)
        config["configurable"]["recorder"].add_rag_step(rag_step)
        return rag_tool.format_for_llm(result)

    return rag_search_tool


def build_structured_output_tool() -> BaseTool:
    def _submit(**kwargs) -> str:
        # Never executed: finish_node reads the tool-call args directly.
        raise RuntimeError("structured_output_tool is handled by finish_node, not executed")

    return StructuredTool.from_function(
        func=_submit,
        name="structured_output_tool",
        description=(
            "Final step: submit the structured answer. Ends the run. "
            "Call it alone, never in the same turn as another tool."
        ),
        args_schema=FinalOutput,
    )

# Define agent state
class State(TypedDict):
    messages: Annotated[list, add_messages]
    AgentOutput: FinalOutput | None
    llm_call_count: int
    run_error: str | None


class cfpb_agent_trace_recorder():
    def __init__(self, requested_model: str, reasoning_effort: ReasoningEffort | None, eval_mode: bool = False):
        self.run_id: str | None = None
        self._qid: str | None = None
        self.eval_mode: bool = eval_mode
        # Requested name is the eval config (run_id). `model` is what the provider
        # actually returned, and falls back to the request so a crashed run still
        # writes a string (TraceRecord.model is required).
        self.requested_model: str = requested_model
        self.model: str = requested_model
        self._model_from_response: bool = False
        self.reasoning_effort: ReasoningEffort | None = reasoning_effort
        self.steps: list[Step] = []
        self.final_output: FinalOutput | None = None
        self.run_error: str | None = None
    
    def set_run_id(self, stamp:str):
        model_slug = self.requested_model.replace(" ", "-")
        reasoning_effort_slug = (self.reasoning_effort or "default").replace(" ", "-")
        self.run_id = f"{stamp}-{model_slug}-{reasoning_effort_slug}"
    
    @property
    def qid(self) -> str | None:
        return self._qid

    def set_qid(self, qid: str):
        self._qid = qid
    
    def add_llm_step(self, llm_result: BaseMessage, latency_ms: int):
        # First response name wins. Missing metadata keeps the requested-model fallback.
        if not self._model_from_response:
            response_model = (llm_result.response_metadata or {}).get("model_name")
            if response_model:
                self.model = response_model
                self._model_from_response = True
        usage = llm_result.usage_metadata or {}
        input_tokens = usage.get("input_tokens", 0)
        output_tokens = usage.get("output_tokens", 0)
        # Cache read / write are subsets of input_tokens with their own prices; None when not reported.
        details = usage.get("input_token_details") or {}
        self.steps.append(LlmStep(kind="llm",
            latency_ms=latency_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=details.get("cache_read"),
            cache_write_tokens=details.get("cache_creation"),
        ))
    
    def add_sql_step(self, sql_step: SqlStep):
        self.steps.append(sql_step)

    def add_rag_step(self, rag_step: RagStep):
        """Written by YJ. Same as add_sql_step: steps are kept in call-completion order."""
        self.steps.append(rag_step)
    
    def add_final_output(self, final_output: FinalOutput):
        self.final_output = final_output
    
    def add_run_error(self, run_error: str):
        self.run_error = run_error
    
    def return_record(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "qid": self.qid,
            "model": self.model,
            "reasoning_effort": self.reasoning_effort,
            "final_output": self.final_output.model_dump(mode="json") if self.final_output else None,
            "run_error": self.run_error,
            "steps": [step.model_dump(mode="json") for step in self.steps],
        }

    def write_trace(self, record, trace_path: Path | None = None):
        trace_dir = Path(trace_path) if trace_path is not None else (
            ROOT / "runs" / self.run_id if self.eval_mode else ROOT / "runs" / "adhoc"
        )
        trace_dir.mkdir(parents=True, exist_ok=True)
        with open(trace_dir / "trace.jsonl", "a") as f:
            f.write(json.dumps(record) + "\n")


def _open_chroma():
    # Imported here so that a test that injects its own collection never touches stores/chroma.
    from complaint_agent.pipeline.build_index import open_collection
    return open_collection()


def _load_embedder():
    # Same reason: loading the ONNX model takes seconds and needs the downloaded weights.
    from complaint_agent.embedding import BgeEmbedder
    return BgeEmbedder()


_DEFAULT_MODEL = "gpt-6.1-terra"
_DEFAULT_REASONING_EFFORT: ReasoningEffort = "low"


def _label(obj: Any, *names: str, default: str | None = "unknown") -> str | None:
    for name in names:
        value = getattr(obj, name, None)
        if isinstance(value, str) and value.strip():
            return value
    return default


class cfpb_Agent():
    def __init__(
        self,
        model: str | None = None,
        llm: BaseChatModel | None = None,
        reasoning_effort: str | None = None,
        con: duckdb.DuckDBPyConnection | None = None,
        sql_description: str | None = None,
        system_prompt: str | None = None,
        chroma_col=None,
        embedder=None,
        vocab: dict[str, frozenset[str]] | None = None,
    ):
        self.llm_call_cap = 8  # counts LLM calls, not tool calls; placeholder until baseline
        self._model_arg = model
        self._llm_arg = llm
        self._reasoning_effort_arg = reasoning_effort
        self.con = con if con is not None else open_readonly(STORE)
        # RAG resources, built once like the DuckDB connection and injectable for tests (temporary Chroma,
        # fake embedder, hand-written vocab). Defaults: stores/chroma, the local bge-small model, and the
        # filter values of the DuckDB above, so both tools accept exactly the same values.
        self.chroma_col = chroma_col if chroma_col is not None else _open_chroma()
        self.embedder = embedder if embedder is not None else _load_embedder()
        self.vocab = vocab if vocab is not None else load_vocab(self.con)
        self.system_prompt = SYSTEM_PROMPT.read_text(encoding="utf-8").strip() if system_prompt is None else system_prompt
        self.build_tools(sql_description)
        self.resolve_llm()
        self.graph = self.build_graph()


    def build_tools(self, sql_description: str | None = None) -> None:
        """Build the SQL and RAG tools, using sql_description when a fake one is supplied.

        The runner hashes "\n".join(t.description for t in self.tools) as tool_description_sha256, so
        adding the RAG tool changes it (accepted 2026-12-20: baseline reuse was only for the finished
        description ablation). The SQL description itself is unchanged (tests/test_baseline_sha.py)."""
        self.tools = [
            build_sql_tool(self.con, sql_description),
            build_rag_tool(self.chroma_col, self.embedder, self.vocab),
        ]
        self.output_tool = build_structured_output_tool()


    def resolve_llm(self) -> None:
        """Use the supplied chat model, or build ChatOpenAI from model and effort."""
        if self._llm_arg is not None:
            self.llm = self._llm_arg
            self.model = self._model_arg or _label(self.llm, "model_name", "model")
            self.reasoning_effort = self._reasoning_effort_arg or _label(
                self.llm, "reasoning_effort", default=None,
            )
        else:
            self.model = self._model_arg or _DEFAULT_MODEL
            self.reasoning_effort = self._reasoning_effort_arg or _DEFAULT_REASONING_EFFORT
            self.llm = ChatOpenAI(model=self.model, reasoning_effort=self.reasoning_effort)
        self.llm_with_tools = self.llm.bind_tools(
            [*self.tools, self.output_tool], tool_choice="required",
        )

    

    def chatbot_node(self, state: State, config: RunnableConfig) -> dict:
        start = time.monotonic()
        llm_result = self.llm_with_tools.invoke(state["messages"])
        latency_ms = int((time.monotonic() - start) * 1000)

        config["configurable"]["recorder"].add_llm_step(llm_result, latency_ms)
        # +1 per LLM call, whatever it returned; never rolled back anywhere
        return {"messages": [llm_result], "llm_call_count": state["llm_call_count"] + 1}
    

    def reject_mixed_node(self, state: State) -> dict:
        calls = state["messages"][-1].tool_calls
        warning = (
            "Do not call sql_select_tool and structured_output_tool in the same turn. "
            "Run the SQL calls first. Call structured_output_tool only after those results are back."
        )
        return {
            "messages": [
                ToolMessage(content=warning, tool_call_id=c["id"], name=c["name"], status="error")
                for c in calls
            ]
        }
    

    def finish_node(self, state: State) -> dict:
        call = next(c for c in state["messages"][-1].tool_calls if c["name"] == "structured_output_tool")
        try:
            return {"AgentOutput": FinalOutput.model_validate(call["args"])}
        except pydantic.ValidationError as e:
            warning = f"The structured output tool returned an invalid response. Please try again. Error: {e}"
            return {"messages": [ToolMessage(content=warning, tool_call_id=call["id"], name=call["name"], status="error")]}
    

    def force_stop_node(self, state: State) -> dict:
        return {"run_error": f"max_iterations reached ({self.llm_call_cap})", "AgentOutput": None}
    

    def route_after_chatbot(self, state: State) -> str:
        calls = getattr(state["messages"][-1], "tool_calls", None) or []
        names = {c["name"] for c in calls}

        if names == {"structured_output_tool"} and len(calls) == 1:
            return "finish"        # before the cap: a submit on the last allowed call is accepted
        if state["llm_call_count"] >= self.llm_call_cap:
            return "force_stop"
        if "structured_output_tool" in names:
            return "reject"        # submit mixed with other tools
        if calls:
            return "tools"         # SQL and / or RAG calls; an unknown tool name gets ToolNode's error message
        return "chatbot"           # no tool call (plain text / invalid_tool_calls); counted, so the cap stops it
    

    def route_after_finish(self, state: State) -> str:
        if isinstance(state["messages"][-1], ToolMessage):
            if state["llm_call_count"] >= self.llm_call_cap:
                return "force_stop"
            return "retry"
        return "end"


    def build_graph(self):
        builder = StateGraph(State)
        builder.add_node("chatbot", self.chatbot_node)
        builder.add_node("tools", ToolNode(self.tools))
        builder.add_node("finish", self.finish_node)
        builder.add_node("reject", self.reject_mixed_node)
        builder.add_node("force_stop", self.force_stop_node)

        builder.add_edge(START, "chatbot")
        builder.add_conditional_edges(
            "chatbot",
            self.route_after_chatbot,
            {"tools": "tools", "finish": "finish", "reject": "reject", "force_stop": "force_stop", "chatbot": "chatbot"},
        )
        builder.add_conditional_edges(
            "finish",
            self.route_after_finish,
            {"retry": "chatbot", "end": END, "force_stop": "force_stop"},
        )
        builder.add_edge("tools", "chatbot")
        builder.add_edge("reject", "chatbot")
        builder.add_edge("force_stop", END)
        return builder.compile()


    def show_graph(self):
        # Notebook-only helper: imported here so running the agent does not need IPython.
        from IPython.display import Image, display
        display(Image(self.graph.get_graph().draw_mermaid_png()))


    def _history_messages(self, chat_hist: list[dict] | None) -> list[BaseMessage]:
        messages: list[BaseMessage] = []
        for turn in chat_hist or []:
            content = turn["content"]
            if turn["role"] == "user":
                messages.append(HumanMessage(content=content))
            elif turn["role"] == "assistant":
                messages.append(AIMessage(content=content))
            else:
                raise ValueError(f"unknown chat_hist role: {turn['role']}")
        return messages


    def invoke(
        self,
        *,
        question: str,
        stamp: str,
        qid: str | None = None,
        eval_mode: bool = False,
        chat_hist: list[dict] | None = None,
        trace_path: Path | None = None,
    ) -> dict[str, Any]:

        recorder = cfpb_agent_trace_recorder(self.model, self.reasoning_effort, eval_mode)
        recorder.set_run_id(stamp)
        config = {"metadata": {"run_id": recorder.run_id, "qid": qid}, "configurable": {"recorder": recorder}}
        if qid:
            recorder.set_qid(qid)
        
        try:
            messages = [SystemMessage(content=self.system_prompt)] if self.system_prompt else []
            messages += self._history_messages(chat_hist)
            messages.append(HumanMessage(content=question))
            result = self.graph.invoke(
                {"messages": messages,
                 "llm_call_count": 0,
                 "run_error": None},
                config=config,
            )

            if result["AgentOutput"]:
                recorder.add_final_output(result["AgentOutput"])
            if result["run_error"]:
                recorder.add_run_error(result["run_error"])
        except Exception as e:
            recorder.add_run_error(f"{type(e).__name__}: {e}")
        finally:
            record = recorder.return_record()

            if recorder.qid is not None:    
                try:
                    TraceRecord.model_validate(record)
                except pydantic.ValidationError as e:
                    record["run_error"] = (record["run_error"] or "") + f"\n[trace schema] {e}"
            recorder.write_trace(record, trace_path)
        return record


if __name__ == "__main__":
    agent = cfpb_Agent()
    question_1 = "In April 2026, what percentage of Citi's credit card complaints had the sub-issue 'Application denied', out of all Citi credit card complaints under the same parent issue? Answer as a percentage to one decimal place."
    question_2 = "Among credit card complaints received in March 2025 from California under the issue 'Trouble using your card', did any consumer say their card was locked while travelling abroad?"
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    result = agent.invoke(question=question_1, stamp=stamp)
    print(result)