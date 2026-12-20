"""RAG tool description: the usage rules the model sees on every call (rules and reasons: design §3)."""

from __future__ import annotations

from complaint_agent.tools.rag_tool import NO_NARRATIVES

RAG_DESCRIPTION = f"""\
Search complaint narratives (the consumers' own words) by meaning. Returns up to k complaints,
most similar first, one passage each, with the complaint's company and product.
The narrative text is available here. When the SQL tool says narrative text is not in the database,
it means the SQL table only: use this tool for anything consumers wrote.

Rules:
1. Use this tool for what consumers describe: situations, reasons, examples. Use SQL for anything
   countable: how many, which is most, shares, trends.
2. Results are the k most similar narratives, not a sample. Never count, rank or estimate
   frequencies from them; every number you report comes from SQL.
3. Filter values must be exact stored values (company = full legal name). Take them from earlier
   SQL output; if you have none, look the value up first, e.g.
   SELECT DISTINCT company FROM complaints WHERE company ILIKE '%chase%'.
   An unknown value returns an error, not an empty result: fix it and search again.
4. "{NO_NARRATIVES}" means no complaint in that scope has a narrative.
   Complaints may still exist (check with SQL). Say so; do not widen the filters to find some.
"""
