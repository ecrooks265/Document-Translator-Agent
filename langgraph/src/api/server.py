from typing import Any, Dict
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sse_starlette.sse import EventSourceResponse
from langchain_core.messages import messages_to_dict
import logging
import traceback
import uuid

from agent.graph import build_graph

logger = logging.getLogger("langgraph-backend")

app = FastAPI(title="LangGraph Stateful API", version="0.1.0")

# The graph now includes the MemorySaver checkpointer internally
GRAPH = build_graph()

@app.get("/ok")
def ok() -> Dict[str, str]:
    return {"status": "ok"}

@app.post("/invoke")
async def invoke(payload: Dict[str, Any]) -> JSONResponse:
    """
    Stateful invoke using thread_id.
    """
    try:
        user_input = payload.get("input", {})
        config = payload.get("config", {})

        if not config or "configurable" not in config or "thread_id" not in config["configurable"]:
            # Never share a fixed thread between callers: that would leak one
            # user's conversation (and uploaded papers) into another's.
            config = {"configurable": {"thread_id": str(uuid.uuid4())}}

        # The checkpointer uses the thread_id to load previous history automatically
        result = await GRAPH.ainvoke(user_input, config=config)
        
        messages = result["messages"][-1].content
            
        return JSONResponse(content={
            "output": {"messages": messages}
        })

    except Exception as e:
        # Log the full traceback server-side only; don't leak internals to clients.
        logger.error("BACKEND CRASH:\n%s", traceback.format_exc())
        return JSONResponse(
            status_code=500,
            content={"detail": f"{type(e).__name__}: {e}"}
        )

@app.post("/stream")
async def stream(payload: Dict[str, Any]):
    user_input = payload.get("input", {})
    config = payload.get("config") or {}
    if "thread_id" not in config.get("configurable", {}):
        config = {"configurable": {"thread_id": str(uuid.uuid4())}}

    async def event_gen():
        try:
            async for chunk in GRAPH.astream(user_input, config=config, stream_mode="values"):
                yield {"event": "chunk", "data": messages_to_dict(chunk.get("messages", []))}
            yield {"event": "done", "data": {"status": "done"}}
        except Exception as e:
            yield {"event": "error", "data": {"error": str(e)}}

    return EventSourceResponse(event_gen())