from typing import Annotated
from typing_extensions import TypedDict
from dotenv import load_dotenv
from langgraph.graph.message import add_messages
from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, START, END

from langchain_core.tools import BaseTool, tool
from complaint_agent.tools.sql_tool import run_sql, open_readonly, format_for_llm
from complaint_agent.tools.sql_description import build_sql_tool_description
from langgraph.prebuilt import ToolNode, tools_condition

from pathlib import Path
from complaint_agent.eval.trace_schema import SqlStep, FinalOutput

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


def build_structured_output_tool(ai_message: FinalOutput) -> BaseTool:
    @tool("structured_output_tool", description="This is the final step tool call to output the structured agent final result")
    def structured_output_tool(ai_message: FinalOutput) -> FinalOutput:
        return ai_message
    return structured_output_tool

# Define agent state
class State(TypedDict):
    messages: Annotated[list, add_messages]
    AgentOutput: FinalOutput | None


class cfpb_Agent():
    def __init__(self):
        self.store = STORE
        self.con = open_readonly(self.store)
        self.tools = [build_sql_tool(self.con)]
        self.state = State()
        self.graph = self.build_graph()
        self.reasoning_effort = "low"
        self.model = "gpt-6.1-terra"
        self.llm = ChatOpenAI(model=self.model, reasoning_effort=self.reasoning_effort)
        self.llm_with_tools = self.llm.bind_tools(self.tools) if self.tools else self.llm
        self.llm_with_tools_and_output = self.llm_with_tools.with_structured_output(FinalOutput, include_raw=True)
        self.builder = self.build_graph()
    

    def chatbot_node(self, state: State) -> dict:
        llm_result = self.llm_with_tools.invoke(state["messages"])
        return {"messages": [llm_result]}
    

    def strucutred_output_node(self, state: State) -> dict:
        res = self.llm_with_tools_and_output.invoke(state["messages"])
        return {"AgentOutput": res["parsed"]}


    def build_graph(self):
        builder = StateGraph(State)
        builder.add_node("chatbot", self.chatbot_node)
        builder.add_node("tools", ToolNode(self.tools))
        builder.add_node("strucutred_output", self.strucutred_output_node)

        builder.add_edge(START, "chatbot")
        builder.add_conditional_edges("chatbot", tools_condition, {"tools": "tools", END: "strucutred_output"})
        builder.add_edge("tools", "chatbot")
        self.graph = builder.compile()
        return self.graph
    

    def invoke(self, *, question: str, qid=None, trace_path=None) -> str:
        result = self.graph.invoke(
            {"messages": [HumanMessage(content=question)]},
            config={"metadata": {"qid": qid if qid else "default"}},
        )
        return result["AgentOutput"]


if __name__ == "__main__":
    agent = cfpb_Agent()
    question = "In April 2026, what percentage of Citi's credit card complaints had the sub-issue 'Application denied', out of all Citi credit card complaints under the same parent issue? Answer as a percentage to one decimal place."
    result = agent.invoke(question=question, qid="sql_call_test")
    print(result)