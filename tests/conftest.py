"""Shared test setup.

A local .env turns LangSmith tracing on. agent.py calls load_dotenv() at import, which never
overrides a variable that is already set, so setting these first keeps fake-model runs out of
the real LangSmith project. CI has no .env and is unaffected.
"""
import os

os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"
