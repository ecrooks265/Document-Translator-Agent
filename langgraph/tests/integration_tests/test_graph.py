"""Live test against real Gemini + Milvus. Runs only when both are configured."""
import os
import socket
from urllib.parse import urlparse

import pytest
from langchain_core.messages import HumanMessage

pytestmark = pytest.mark.anyio


def _milvus_up() -> bool:
    u = urlparse(os.getenv("MILVUS_URI", ""))
    if not u.hostname:
        return False
    try:
        socket.create_connection((u.hostname, u.port or 19530), timeout=2).close()
        return True
    except OSError:
        return False


@pytest.mark.skipif(not os.getenv("GOOGLE_API_KEY") or not _milvus_up(),
                    reason="needs GOOGLE_API_KEY and a reachable MILVUS_URI")
async def test_agent_answers_question() -> None:
    from agent.graph import build_graph

    graph = build_graph()
    res = await graph.ainvoke(
        {"messages": [HumanMessage(content="What is a transformer?")], "domain": "AI", "context_docs": []},
        config={"configurable": {"thread_id": "integration"}},
    )
    assert res["messages"][-1].content
