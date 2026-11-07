from typing import Annotated
from typing_extensions import TypedDict
from dotenv import load_dotenv
from langgraph.graph.message import add_messages
from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, START, END

load_dotenv()

class State(TypedDict):
    messages: Annotated[list, add_messages]


# llm = ChatOpenAI(model="gpt-6.1-terra",reasoning_effort="low")
llm = ChatOpenAI(model="gpt-5.4-mini",temperature=0.2,reasoning_effort="low")

def chatbot_node(state: State) -> dict:
    return {"messages": [llm.invoke(state["messages"])]}

builder = StateGraph(State)
builder.add_node("chatbot", chatbot_node)
builder.add_edge(START, "chatbot")
builder.add_edge("chatbot", END)
graph = builder.compile()

result = graph.invoke(
    {"messages": [HumanMessage(content="Hello, how are you?")]},
    config={"metadata": {"qid": "hello"}},
)

message = result["messages"][-1]
print(message.content)
print(message.response_metadata["model_name"])
print(message.usage_metadata["total_tokens"])