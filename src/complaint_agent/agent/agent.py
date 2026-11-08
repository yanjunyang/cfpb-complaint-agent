from typing import Annotated
from typing_extensions import TypedDict
from dotenv import load_dotenv
from langgraph.graph.message import add_messages
from langchain_core.messages import HumanMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, START, END

from langchain_core.tools import BaseTool, tool
from complaint_agent.tools.sql_tool import run_sql, open_readonly, format_for_llm
from complaint_agent.tools.sql_description import build_sql_tool_description
from langgraph.prebuilt import ToolNode, tools_condition

from pathlib import Path
from complaint_agent.eval.trace_schema import FinalOutput, ReasoningEffort, SqlStep

from IPython.display import Image, display

import pydantic

load_dotenv()

# Set database connection
ROOT = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
STORE = ROOT / "stores" / "complaints.duckdb"

# Build SQL tool
def build_sql_tool(con) -> BaseTool:
    description = build_sql_tool_description(con=con, max_rows=100)

    @tool("sql_select_tool", description=description)
    def sql_select_tool(query: str) -> str:
        """Run one SELECT against the complaints table."""
        sql_result = run_sql(con, query)
        sql_step = sql_result.to_step(query)
        return format_for_llm(sql_result)

    return sql_select_tool


def build_structured_output_tool() -> BaseTool:
    @tool(
        "structured_output_tool",
        description="Final step: return the structured agent result. This tool cannot be used with other tools simultaneously",
    )
    def structured_output_tool(ai_message: FinalOutput) -> FinalOutput:
        return ai_message

    return structured_output_tool

# Define agent state
class State(TypedDict):
    messages: Annotated[list, add_messages]
    AgentOutput: FinalOutput | None
    tool_call_count: int
    run_error: str | None


class cfpb_Agent():
    def __init__(self):
        self.store = STORE
        self.con = open_readonly(self.store)
        self.tools = [build_sql_tool(self.con)]
        self.output_tool = build_structured_output_tool()
        self.tool_call_cap = 5
        self.state = State()
        self.reasoning_effort: ReasoningEffort = "low"
        self.model = "gpt-6.1-terra"
        self.llm = ChatOpenAI(model=self.model, reasoning_effort=self.reasoning_effort)
        self.llm_with_tools = self.llm_with_tools = self.llm.bind_tools([*self.tools, self.output_tool],tool_choice="required",)
        self.llm_with_tools_and_output = self.llm_with_tools.with_structured_output(FinalOutput, include_raw=True)
        self.graph = self.build_graph()
    

    def chatbot_node(self, state: State) -> dict:
        llm_result = self.llm_with_tools.invoke(state["messages"])
        calls = getattr(llm_result, "tool_calls", None) or []
        tool_call_count = len(calls)
        return {"messages": [llm_result], "tool_call_count": state["tool_call_count"] + tool_call_count}
    

    def reject_mixed_node(self, state: State) -> dict:
        calls = state["messages"][-1].tool_calls
        pending_sql = len(calls)
        warning = (
            "Do not call sql_select_tool and structured_output_tool in the same turn. "
            "Run the SQL calls first. Call structured_output_tool only after those results are back."
        )
        return {
            "messages": [
                ToolMessage(content=warning, tool_call_id=c["id"], name=c["name"], status="error")
                for c in calls
            ],
            "tool_call_count": state["tool_call_count"] - pending_sql, # subtract the tool count for rejected tool calls
        }
    

    def finish_node(self, state: State) -> dict:
        call = next(c for c in state["messages"][-1].tool_calls if c["name"] == "structured_output_tool")
        try:
            return {"AgentOutput": FinalOutput.model_validate(call["args"]["ai_message"])}
        except pydantic.ValidationError as e:
            warning = f"The structured output tool returned an invalid response. Please try again. Error: {e}"
            return {"messages": [ToolMessage(content=warning, tool_call_id=call["id"], name=call["name"], status="error")]}
    

    def force_stop_node(self, state: State) -> dict:
        return {"run_error": f"max_iterations reached or will reach ({self.tool_call_cap})", "AgentOutput": None}
    

    def route_after_chatbot(self, state: State) -> str:
        calls = getattr(state["messages"][-1], "tool_calls", None) or []
        names = {c["name"] for c in calls}
        pending_sql = len(calls)
        already_requested = state["tool_call_count"] - pending_sql

        if "structured_output_tool" in names and "sql_select_tool" in names:
            return "reject"
        if "structured_output_tool" in names:
            return "finish"
        if already_requested >= self.tool_call_cap or state["tool_call_count"] > self.tool_call_cap:
            return "force_stop"
        return "tools"
    

    def route_after_finish(self, state: State) -> str:
        if isinstance(state["messages"][-1], ToolMessage):
            if state["tool_call_count"] >= self.tool_call_cap:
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
            {"tools": "tools", "finish": "finish", "reject": "reject", "force_stop": "force_stop"},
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
        display(Image(self.graph.get_graph().draw_mermaid_png()))


    def invoke(self, *, question: str, qid=None, trace_path=None) -> str:
        result = self.graph.invoke(
            {"messages": [HumanMessage(content=question)],
             "tool_call_count": 0,
             "run_error": None},
            config={"metadata": {"qid": qid if qid else "default"}},
        )
        return result["AgentOutput"]


if __name__ == "__main__":
    agent = cfpb_Agent()
    question_1 = "In April 2026, what percentage of Citi's credit card complaints had the sub-issue 'Application denied', out of all Citi credit card complaints under the same parent issue? Answer as a percentage to one decimal place."
    question_2 = "In April 2029, what percentage of Citi's credit card complaints had the sub-issue 'Application denied', out of all Citi credit card complaints under the same parent issue? Answer as a percentage to one decimal place."
    result = agent.invoke(question=question_1, qid="sql_call_test")
    print(result)