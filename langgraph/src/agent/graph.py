from __future__ import annotations

import asyncio
import hashlib
import os
from typing import Annotated, Any, Dict, List, Optional, TypedDict

from dotenv import load_dotenv
from langchain_core.documents import Document
from langchain_core.messages import AnyMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from langchain_milvus import Milvus
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition

# --- Environment Configuration ---
# load_dotenv() must run before any os.getenv() so a local .env is honoured.
load_dotenv()

COLLECTION_PREFIX = os.getenv("MILVUS_COLLECTION", "research_rag")
MILVUS_URI = os.getenv("MILVUS_URI", "http://localhost:19530")
TRANSLATOR_URL = os.getenv("TRANSLATOR_URL", "http://localhost:8080/sse")
EMB_MODEL = os.getenv("EMBEDDING_MODEL", "models/gemini-embedding-001")
LLM_MODEL = os.getenv("LLM_MODEL", "gemini-2.5-flash")
RETRIEVAL_K = int(os.getenv("RETRIEVAL_K", "4"))
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "800"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "100"))


# =============================================================================
# 1) Tools & State
# =============================================================================
async def _call_translator(text: str, target_language: str, endpoint: str) -> str:
    """Call the translator MCP service over streamable HTTP (``/mcp``) or legacy SSE (``/sse``)."""
    from mcp import ClientSession

    if endpoint.rstrip("/").endswith("/sse"):
        from mcp.client.sse import sse_client

        transport = sse_client(endpoint)
    else:
        try:  # name changed in mcp 2.x
            from mcp.client.streamable_http import streamable_http_client as http_client
        except ImportError:
            from mcp.client.streamable_http import streamablehttp_client as http_client

        transport = http_client(endpoint)

    async with transport as streams:
        read_stream, write_stream = streams[0], streams[1]
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            result = await session.call_tool(
                "translate_text",
                arguments={"text": text, "target_language": target_language},
            )
            # FastMCP returns a list of content blocks; the first holds the text.
            return result.content[0].text


@tool
async def translate_content(text: str, target_language: str) -> str:
    """Translate text into another language using the translation microservice.

    Args:
        text: The text to translate.
        target_language: Target language as an English name (e.g. "French",
            "Chinese (Simplified)") or an ISO code (e.g. "fr", "zh-CN").
    """
    try:
        return await _call_translator(text, target_language, TRANSLATOR_URL)
    except Exception as e:  # surface the failure to the model instead of crashing the graph
        return f"Failed to connect to translation service: {e}"


class AgentState(TypedDict, total=False):
    messages: Annotated[list, add_messages]
    context_docs: List[Dict[str, str]]  # From Streamlit: [{'filename':..., 'content':...}]
    domain: str  # AI, Security, or Other
    retrieved_contexts: List[str]  # Formatted Milvus results for the current question
    retrieved_sources: List[str]  # Filenames behind retrieved_contexts
    retrieved_for: str  # The question the contexts were retrieved for
    indexed_hashes: List[str]  # Documents already ingested in this thread


# =============================================================================
# 2) Helpers
# =============================================================================
def get_vectorstore(domain: str, drop_existing: bool = False) -> Milvus:
    coll_name = f"{COLLECTION_PREFIX}_{domain.lower()}"
    embeddings = GoogleGenerativeAIEmbeddings(model=EMB_MODEL)
    index_params = {"index_type": "HNSW", "metric_type": "COSINE", "params": {"M": 16, "efConstruction": 200}}
    return Milvus(
        embedding_function=embeddings,
        collection_name=coll_name,
        connection_args={"uri": MILVUS_URI},
        index_params=index_params,
        auto_id=True,
        drop_old=drop_existing,
    )


def doc_hash(doc: Dict[str, str]) -> str:
    """Stable fingerprint of an uploaded document (filename + content)."""
    h = hashlib.sha256()
    h.update(doc.get("filename", "").encode("utf-8"))
    h.update(b"\0")
    h.update(doc.get("content", "").encode("utf-8"))
    return h.hexdigest()


def latest_user_query(messages: List[AnyMessage]) -> str:
    """Return the text of the most recent human message.

    After a tool call the last message is a ToolMessage, so ``messages[-1]``
    must not be used as the retrieval query.
    """
    for msg in reversed(messages):
        if isinstance(msg, HumanMessage) or getattr(msg, "type", None) == "human":
            content = msg.content
            if isinstance(content, list):  # multimodal content blocks
                return " ".join(b.get("text", "") for b in content if isinstance(b, dict))
            return str(content)
    return ""


def format_context(results: List[Document]) -> tuple[str, List[str]]:
    """Format retrieved chunks and return (context_text, unique_source_filenames)."""
    sources: List[str] = []
    blocks = []
    for res in results:
        fname = res.metadata.get("filename", "unknown")
        if fname not in sources:
            sources.append(fname)
        blocks.append(f"SOURCE: {fname}\nCONTENT: {res.page_content}")
    return "\n\n".join(blocks), sources


# =============================================================================
# 3) Nodes
# =============================================================================
async def ingest_node(state: AgentState, config: RunnableConfig) -> Dict[str, Any]:
    """Split newly uploaded documents into chunks and add them to Milvus.

    Documents already ingested in this thread are skipped, so re-sending the
    same uploads with every chat message no longer duplicates vectors.
    """
    docs_to_index = state.get("context_docs") or []
    already = set(state.get("indexed_hashes") or [])
    new_docs = [(d, doc_hash(d)) for d in docs_to_index if d.get("content", "").strip()]
    new_docs = [(d, h) for d, h in new_docs if h not in already]
    if not new_docs:
        return {"context_docs": []}

    domain = state.get("domain", "Other")
    vs = get_vectorstore(domain)
    splitter = RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)

    all_chunks = [
        Document(page_content=chunk, metadata={"filename": doc["filename"], "domain": domain})
        for doc, _ in new_docs
        for chunk in splitter.split_text(doc["content"])
    ]
    if all_chunks:
        await vs.aadd_documents(all_chunks)
        for _ in range(5):  # wait briefly until Milvus reports the new entities
            if vs.col is not None and vs.col.num_entities > 0:
                break
            await asyncio.sleep(1)

    return {
        "context_docs": [],
        "indexed_hashes": sorted(already | {h for _, h in new_docs}),
    }


async def reason_node(state: AgentState) -> Dict[str, Any]:
    """Retrieve from Milvus (once per question) and decide whether translation is needed."""
    user_query = latest_user_query(state["messages"])
    domain = state.get("domain", "Other")

    update: Dict[str, Any] = {}
    if state.get("retrieved_for") == user_query and state.get("retrieved_contexts"):
        context_text = state["retrieved_contexts"][-1]
    else:
        vs = get_vectorstore(domain)
        results = await vs.asimilarity_search(user_query, k=RETRIEVAL_K)
        context_text, sources = format_context(results)
        update = {
            "retrieved_contexts": [context_text],
            "retrieved_sources": sources,
            "retrieved_for": user_query,
        }

    if not context_text:
        context_text = "(no matching documents were found in the data store)"

    system_prompt = f"""#Role: Research Expert in {domain}.
#Task: Answer the user using ONLY the context below.
#Context:
{context_text}
#Requirements:
1. Identify up to 2 most relevant papers in the context.
2. Answer the user using information from those papers only.
3. If the context does not contain the answer, say so plainly. Do not use outside sources.
4. If the user's language differs from the papers, use 'translate_content' to translate.
5. You MUST stop calling tools once you have the final answer in the user's language.
"""
    llm = ChatGoogleGenerativeAI(model=LLM_MODEL, temperature=0.1).bind_tools([translate_content])
    resp = await llm.ainvoke([SystemMessage(content=system_prompt)] + state["messages"])
    return {"messages": [resp], **update}


async def generate_node(state: AgentState) -> Dict[str, Any]:
    """Format the final answer, citing only sources that were actually retrieved."""
    llm = ChatGoogleGenerativeAI(model=LLM_MODEL, temperature=0.2)
    sources = state.get("retrieved_sources") or []
    context_text = (state.get("retrieved_contexts") or [""])[-1]
    source_list = "\n".join(f"- {s}" for s in sources) or "- (none)"

    format_instructions = f"""#Format Requirements:
- Return the response in structured markdown, in the same language as the user's question.
- Start with a direct answer.
- End with a "References" section (translate the heading into the user's language).
- Only cite papers from the ALLOWED SOURCES list. Take each paper's title from its
  text in the CONTEXT; if the title is not visible, cite the filename instead.
- Never invent authors, titles, venues, years or URLs. If no sources are listed,
  say that no supporting documents were found.

#ALLOWED SOURCES:
{source_list}

#CONTEXT:
{context_text}
"""
    payload = [
        SystemMessage(content=format_instructions),
        HumanMessage(
            content=(
                f"User question:\n{latest_user_query(state['messages'])}\n\n"
                f"Draft answer:\n{state['messages'][-1].content}"
            )
        ),
    ]
    resp = await llm.ainvoke(payload)
    return {"messages": [resp]}


# =============================================================================
# 4) Graph Construction
# =============================================================================
def build_graph(checkpointer: Optional[Any] = None):
    workflow = StateGraph(AgentState)

    workflow.add_node("ingest", ingest_node)
    workflow.add_node("reason", reason_node)
    workflow.add_node("tools", ToolNode([translate_content]))
    workflow.add_node("generate", generate_node)

    workflow.set_entry_point("ingest")
    workflow.add_edge("ingest", "reason")
    workflow.add_conditional_edges("reason", tools_condition, {"tools": "tools", END: "generate"})
    workflow.add_edge("tools", "reason")
    workflow.add_edge("generate", END)

    return workflow.compile(checkpointer=checkpointer if checkpointer is not None else MemorySaver())


graph = build_graph()
