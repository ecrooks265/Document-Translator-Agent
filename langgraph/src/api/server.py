from typing import Any, Dict
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sse_starlette.sse import EventSourceResponse
from langchain_core.messages import messages_to_dict
import traceback

from agent.graph import build_graph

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
            # Fallback for testing, though your app.py should always send one
            config = {"configurable": {"thread_id": "default-session"}}

        # The checkpointer uses the thread_id to load previous history automatically
        result = await GRAPH.ainvoke(user_input, config=config)
        
        messages = result["messages"][-1].content
            
        return JSONResponse(content={
            "output": {"messages": messages}
        })

    except Exception as e:
        error_trace = traceback.format_exc()
        print(f"BACKEND CRASH:\n{error_trace}") 
        return JSONResponse(
            status_code=500,
            content={"detail": str(e), "traceback": error_trace}
        )

@app.post("/stream")
async def stream(payload: Dict[str, Any]):
    user_input = payload.get("input", {})
    config = payload.get("config", {"configurable": {"thread_id": "default-session"}})

    async def event_gen():
        try:
            async for chunk in GRAPH.astream(user_input, config=config, stream_mode="values"):
                yield {"event": "chunk", "data": messages_to_dict(chunk.get("messages", []))}
            yield {"event": "done", "data": {"status": "done"}}
        except Exception as e:
            yield {"event": "error", "data": {"error": str(e)}}

    return EventSourceResponse(event_gen())