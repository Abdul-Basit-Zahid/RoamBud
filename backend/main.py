"""
RoamBud FastAPI Backend
Provides SSE streaming endpoint for the LangGraph agent pipeline.
"""
import asyncio
import json
import sys
import os

# Ensure project root is on path so relative imports work
sys.path.insert(0, os.path.dirname(__file__))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from graph.state import RoamBudState
from agents.supervisor import supervisor_node
from agents.flight_agent import flight_agent_node
from agents.hotel_agent import hotel_agent_node
from agents.activities_agent import activities_agent_node
from agents.budget_agent import budget_agent_node


app = FastAPI(title="RoamBud API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


from typing import Optional

class TravelRequest(BaseModel):
    message: str
    origin_city: Optional[str] = None
    state_snapshot: Optional[dict] = None


# ── Node registry ────────────────────────────────────────────────────────────

NODE_FNS = {
    "supervisor":       (supervisor_node,        "Parsing your travel request..."),
    "flight_agent":     (flight_agent_node,      "Searching for optimal flights..."),
    "hotel_agent":      (hotel_agent_node,       "Finding hotels that match your vibe..."),
    "activities_agent": (activities_agent_node,  "Curating day-by-day activities..."),
    "budget_agent":     (budget_agent_node,      "Validating budget and assembling itinerary..."),
}

# The ordered traversal used only to assign step numbers
NODE_ORDER = ["supervisor", "flight_agent", "hotel_agent", "activities_agent", "budget_agent"]


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


async def _run_pipeline(message: str, origin_city: str = None, state_snapshot: dict = None):
    """Execute the agent graph respecting next_node routing."""

    # Build initial state
    if state_snapshot:
        state = dict(state_snapshot)
        state["raw_user_input"] = message
        state["agent_log"] = list(state.get("agent_log", []))
        state["next_node"] = "supervisor"
        # Preserve sequential Q&A fields
        state["clarification_step"] = state_snapshot.get("clarification_step") or 0
        state["collected_answers"] = dict(state_snapshot.get("collected_answers") or {})
        if "user_preferences" in state and state["user_preferences"]:
            state["user_preferences"] = dict(state["user_preferences"])
            if origin_city:
                state["user_preferences"]["origin_city"] = origin_city
    else:
        state: RoamBudState = {
            "raw_user_input": message,
            "user_preferences": None,   # supervisor will always build this
            "total_budget": 2500.0,
            "next_node": "supervisor",
            "iteration_count": 0,
            "flight_options": None,
            "flight_itinerary": None,
            "hotel_options": None,
            "hotel_itinerary": None,
            "activity_options": None,
            "activity_itinerary": None,
            "current_costs": {"flights": 0.0, "hotels": 0.0, "activities": 0.0, "general_expenses": 0.0, "food_per_day": 0.0, "taxi_per_day": 0.0},
            "budget_remaining": 2500.0,
            "budget_ok": True,
            "supervisor_notes": "",
            "agent_log": [],
            "final_itinerary": None,
            "error": None,
            "clarification_step": 0,
            "collected_answers": {},
        }

    yield _sse("pipeline_start", {"total_steps": len(NODE_ORDER)})

    current_node = "supervisor"
    visited = set()

    while current_node and current_node not in ("END", "user_clarification") and current_node not in visited:
        visited.add(current_node)

        node_fn, description = NODE_FNS.get(current_node, (None, ""))
        if node_fn is None:
            break

        step = NODE_ORDER.index(current_node) + 1 if current_node in NODE_ORDER else 0

        yield _sse("node_start", {
            "step": step,
            "node": current_node,
            "description": description,
        })

        try:
            update = await asyncio.to_thread(node_fn, state)
            state.update(update)
        except Exception as e:
            yield _sse("error", {"node": current_node, "message": str(e)})
            return

        # Build snapshot for SSE
        snapshot = {
            "user_preferences": state.get("user_preferences"),
            "total_budget": state.get("total_budget"),
            "current_costs": state.get("current_costs"),
            "budget_remaining": state.get("budget_remaining"),
            "budget_ok": state.get("budget_ok"),
            "supervisor_notes": state.get("supervisor_notes"),
            "agent_log": state.get("agent_log", [])[-5:],
            "flight_itinerary": state.get("flight_itinerary"),
            "hotel_itinerary": state.get("hotel_itinerary"),
            "activity_itinerary": state.get("activity_itinerary"),
            "next_node": state.get("next_node"),
            # Sequential Q&A fields — must round-trip to frontend
            "clarification_step": state.get("clarification_step", 0),
            "collected_answers": state.get("collected_answers") or {},
        }

        next_node = state.get("next_node", "END")

        # Supervisor asked for clarification — stop pipeline, return question to user
        if next_node == "user_clarification":
            yield _sse("clarification_required", {
                "step": step,
                "node": current_node,
                "question": state.get("supervisor_notes"),
                "state_snapshot": snapshot,
            })
            return

        # Supervisor finished parsing and is ready to search — tell the user
        if current_node == "supervisor":
            dest = state.get("user_preferences", {}).get("destination", "your destination")
            yield _sse("chat_ack", {
                "message": f"Got it! Fetching live prices for **{dest}** now — flights, hotels and activities..."
            })

        yield _sse("node_complete", {
            "step": step,
            "node": current_node,
            "state_snapshot": snapshot,
            "log": state.get("agent_log", [])[-1] if state.get("agent_log") else "",
        })

        current_node = next_node

    # All nodes done — emit final itinerary
    yield _sse("pipeline_complete", {
        "final_itinerary": state.get("final_itinerary"),
        "agent_log": state.get("agent_log", []),
    })


@app.post("/api/plan")
async def plan_trip(request: TravelRequest):
    """Stream the full agent pipeline execution via SSE."""
    return StreamingResponse(
        _run_pipeline(request.message, request.origin_city, request.state_snapshot),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "RoamBud API"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8001, reload=True)
