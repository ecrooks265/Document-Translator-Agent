"""Offline tests for the agent graph: Milvus and Gemini are replaced by fakes."""
from typing import Any, List

import pytest
from langchain_core.documents import Document
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

import agent.graph as g

pytestmark = pytest.mark.anyio


class FakeVS:
    def __init__(self, store: "FakeStore"):
        self.store = store
        self.col = type("Col", (), {"num_entities": 1})()

    async def aadd_documents(self, docs: List[Document]):
        self.store.added += docs

    async def asimilarity_search(self, query: str, k: int = 4):
        self.store.searches.append(query)
        return [Document(page_content="Transformers use attention.", metadata={"filename": "AI1.pdf"}),
                Document(page_content="More on attention.", metadata={"filename": "AI1.pdf"}),
                Document(page_content="RNNs are older.", metadata={"filename": "AI2.pdf"})]


class FakeStore:
    def __init__(self):
        self.added: List[Document] = []
        self.searches: List[str] = []


class FakeLLM:
    """Stands in for ChatGoogleGenerativeAI; records prompts, returns scripted replies."""
    calls: List[Any] = []
    script: List[AIMessage] = []

    def __init__(self, *a, **kw):
        pass

    def bind_tools(self, tools):
        return self

    async def ainvoke(self, messages):
        FakeLLM.calls.append(messages)
        return FakeLLM.script.pop(0) if FakeLLM.script else AIMessage(content="final")


@pytest.fixture
def fakes(monkeypatch):
    store = FakeStore()
    monkeypatch.setattr(g, "get_vectorstore", lambda domain, drop_existing=False: FakeVS(store))
    monkeypatch.setattr(g, "ChatGoogleGenerativeAI", FakeLLM)
    FakeLLM.calls, FakeLLM.script = [], []
    return store


def test_latest_user_query_skips_tool_messages():
    msgs = [HumanMessage(content="What is attention?"),
            AIMessage(content="", tool_calls=[{"name": "translate_content", "args": {}, "id": "1"}]),
            ToolMessage(content="¿Qué es la atención?", tool_call_id="1")]
    assert g.latest_user_query(msgs) == "What is attention?"


def test_format_context_dedupes_sources():
    text, sources = g.format_context([Document(page_content="a", metadata={"filename": "x.pdf"}),
                                      Document(page_content="b", metadata={"filename": "x.pdf"}),
                                      Document(page_content="c", metadata={"filename": "y.pdf"})])
    assert sources == ["x.pdf", "y.pdf"] and "SOURCE: y.pdf" in text


async def test_ingest_skips_already_indexed(fakes):
    doc = {"filename": "a.pdf", "content": "hello " * 500}
    first = await g.ingest_node({"context_docs": [doc], "domain": "AI"}, {})
    n = len(fakes.added)
    assert n > 0 and len(first["indexed_hashes"]) == 1
    await g.ingest_node({"context_docs": [doc], "domain": "AI", "indexed_hashes": first["indexed_hashes"]}, {})
    assert len(fakes.added) == n  # nothing re-added


async def test_full_graph_retrieves_once_and_cites_only_retrieved(fakes, monkeypatch):
    # 1st reason call asks for a translation, 2nd gives the answer, then generate formats it
    FakeLLM.script = [
        AIMessage(content="", tool_calls=[{"name": "translate_content",
                                           "args": {"text": "Attention", "target_language": "es"},
                                           "id": "t1"}]),
        AIMessage(content="La atención es ..."),
        AIMessage(content="**Respuesta** ... Referencias: AI1.pdf"),
    ]

    async def fake_translator(text, lang, endpoint):
        return "Atención"
    monkeypatch.setattr(g, "_call_translator", fake_translator)

    graph = g.build_graph()
    out = await graph.ainvoke(
        {"messages": [HumanMessage(content="¿Qué es la atención?")], "domain": "AI", "context_docs": []},
        config={"configurable": {"thread_id": "t"}},
    )
    assert fakes.searches == ["¿Qué es la atención?"]  # not re-queried with the tool output
    assert out["retrieved_sources"] == ["AI1.pdf", "AI2.pdf"]
    gen_system = FakeLLM.calls[-1][0].content
    assert "- AI1.pdf" in gen_system and "Transformers use attention." in gen_system
    assert out["messages"][-1].content.startswith("**Respuesta**")
