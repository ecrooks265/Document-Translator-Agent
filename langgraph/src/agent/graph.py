from __future__ import annotations
import os
import asyncio #
from pathlib import Path
import uuid
from dotenv import load_dotenv
from typing import Any, Dict, List, TypedDict, Annotated
from langchain_core.tools import tool
from langchain_core.messages import SystemMessage, HumanMessage, ToolMessage
from langchain_core.documents import Document
from langchain_core.runnables import RunnableConfig
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from langchain_milvus import Milvus
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langgraph.graph import StateGraph, END
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.checkpoint.memory import MemorySaver
from mcp import ClientSession
from mcp.client.sse import sse_client


# --- Environment Configuration ---
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
load_dotenv()

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
COLLECTION_PREFIX = os.getenv("MILVUS_COLLECTION", "research_rag")
MILVUS_URI = os.getenv("MILVUS_URI", "http://34.170.32.89:19530")
EMB_MODEL = "models/gemini-embedding-001"

# =============================================================================
# 1) Tools & State
# =============================================================================
@tool
async def translate_content(text: str, target_language: str) -> str:
    """
    Translates research paper snippets into English, Spanish, French, or Italian 
    using a dedicated translation microservice.
    """
    endpoint = os.getenv("TRANSLATOR_URL", "https://translator-service-486915183671.us-east1.run.app/sse")    
    try:
        # SSE connection
        async with sse_client(endpoint) as (read_stream, write_stream):
            # Start a session with the FastMCP server
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                
                # Call the tool
                result = await session.call_tool(
                    "translate_text", 
                    arguments={
                        "text": text, 
                        "target_language": target_language
                    }
                )
                
                # FastMCP returns a list of content blocks; we grab the text from the first one
                return result.content[0].text
                
    except Exception as e:
        return f"Failed to connect to translation service: {str(e)}"
    
class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    context_docs: List[Dict[str, str]]  # From Streamlit: [{'filename':..., 'content':...}]
    domain: str                        # AI, Security, or Other
    retrieved_contexts: List[str]      # To store Milvus results

# =============================================================================
# 2) Milvus Utilities (Preserving your Logic)
# =============================================================================

def get_vectorstore(domain: str, drop_existing: bool = False):
    coll_name = f"{COLLECTION_PREFIX}_{domain.lower()}"
    embeddings = GoogleGenerativeAIEmbeddings(model=EMB_MODEL)
    
    index_params = {"index_type": "HNSW", "metric_type": "COSINE", "params": {"M": 16, "efConstruction": 200}}

    return Milvus(
        embedding_function=embeddings,
        collection_name=coll_name,
        connection_args={"uri": MILVUS_URI},
        index_params=index_params,
        auto_id=True,
        drop_old=drop_existing
    )
# =============================================================================
# 3) Nodes
# =============================================================================

async def ingest_node(state: AgentState, config: RunnableConfig):
    """Parses context_docs, splits into chunks, and uploads to Milvus."""
    docs_to_index = state.get("context_docs", [])
    if not docs_to_index:
        return state
    
    domain = state.get("domain", "Other")
    vs = get_vectorstore(domain)
    
    text_splitter = RecursiveCharacterTextSplitter(chunk_size=800, chunk_overlap=100)
    
    all_chunks = []
    for doc in docs_to_index:
        chunks = text_splitter.split_text(doc['content'])
        for chunk in chunks:
            all_chunks.append(Document(
                page_content=chunk, 
                metadata={"filename": doc['filename'], "domain": domain}
            ))
    
    if all_chunks:
        await vs.aadd_documents(all_chunks)
        for _ in range(5):
            count = vs.col.num_entities
            if count > 0:
                break
            await asyncio.sleep(1)
    
    return state

async def reason_node(state: AgentState) -> Dict[str, Any]:
    """Retrieves from Milvus and decides if translation is needed."""
    user_query = state["messages"][-1].content
    domain = state.get("domain", "Other")
    
    # Connect to the collection populated in the ingest_node
    vs = get_vectorstore(domain)
    search_results = await vs.asimilarity_search(user_query, k=4)
    
    context_text = "\n\n".join([
        f"SOURCE: {res.metadata['filename']}\nCONTENT: {res.page_content}" 
        for res in search_results
    ])

    system_prompt = f"""#Role: Research Expert in {domain}.
    #Task: Answer the user using the context below.
    #Context: {context_text}
    #Requirements:
    1. Identify up to 2 most relevant papers.
    2. Answer the user using information from these relevant papers
    3. If the user language differs from the papers, use 'translate_content'.
    4. You MUST end the loop once you have the final answer in the user's language.
    5. Ensure that generated content is from a relevant paper.
    6. Ensure that the "References" section is correct and uses the correct title of the paper.
    7. If a document does not have a file, get the paper title from the paper.
    """
    
    llm = ChatGoogleGenerativeAI(model="gemini-2.5-flash", temperature=0.1).bind_tools([translate_content])
    resp = await llm.ainvoke([SystemMessage(content=system_prompt)] + state["messages"])
    
    return {"messages": [resp], "retrieved_contexts": [context_text]}

async def generate_node(state: AgentState) -> Dict[str, Any]:
    """Final output formatting as per requirements."""
    llm = ChatGoogleGenerativeAI(model="gemini-2.5-flash", temperature=0.2)
    
    format_instructions = """
    #Format Requirements:
    - Return the response in structured markdown.
    - Respond in the user's language.
    - Start with a direct answer.
    - Provide a "References" section listing the titles of the 2 most relevant papers used, using the contents of the papers as sources.
    - Cite all references in the "References" section with proper style and titling.
    """
    
    last_msg_content = state["messages"][-1].content
        
    payload = [
        SystemMessage(content=format_instructions),
        HumanMessage(content=last_msg_content)
    ]
    
    resp = await llm.ainvoke(payload)
    
    return {"messages": [resp]}
# =============================================================================
# 4) Graph Construction
# =============================================================================

def build_graph():
    workflow = StateGraph(AgentState)

    workflow.add_node("ingest", ingest_node)
    workflow.add_node("reason", reason_node)
    workflow.add_node("tools", ToolNode([translate_content]))
    workflow.add_node("generate", generate_node)

    workflow.set_entry_point("ingest")
    workflow.add_edge("ingest", "reason")
    
    workflow.add_conditional_edges(
        "reason",
        tools_condition,
        {"tools": "tools", END: "generate"}
    )
    
    workflow.add_edge("tools", "reason")
    workflow.add_edge("generate", END)

    return workflow.compile(checkpointer=MemorySaver())

graph = build_graph()