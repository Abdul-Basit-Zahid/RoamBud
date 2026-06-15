"""
Budget Agent — Validates final costs against user budget
and assembles the complete itinerary package.
"""
from typing import Any, Dict

from graph.state import RoamBudState


def budget_agent_node(state: RoamBudState) -> Dict[str, Any]:
    costs = state["current_costs"]
    budget = state["total_budget"]
    prefs = state["user_preferences"]
    log = list(state.get("agent_log", []))

    gen_exp = costs.get("general_expenses", 0.0)
    total_spent = costs["flights"] + costs["hotels"] + costs["activities"] + gen_exp
    remaining = budget - total_spent
    budget_ok = remaining >= 0

    pct = (total_spent / budget * 100) if budget > 0 else 0
    log.append(
        f"[Budget Agent] Total: ${total_spent:.0f} / ${budget:.0f} ({pct:.1f}%). "
        f"Remaining: ${remaining:.0f}. Status: {'✓ OK' if budget_ok else '✗ OVER BUDGET'}"
    )

    food_est = costs.get("food_per_day", 40.0)
    taxi_est = costs.get("taxi_per_day", 20.0)

    # Assemble final itinerary
    final_itinerary = {
        "destination": prefs["destination"],
        "departure_date": prefs["departure_date"],
        "return_date": prefs["return_date"],
        "duration_days": prefs["duration_days"],
        "style_vibe": prefs["style_vibe"],
        "flight": state.get("flight_itinerary"),
        "hotel": state.get("hotel_itinerary"),
        "activities": state.get("activity_itinerary", []),
        "general_expenses_details": {
            "food_per_day": food_est,
            "taxi_per_day": taxi_est,
            "food_total": food_est * prefs["duration_days"],
            "taxi_total": taxi_est * prefs["duration_days"],
            "total": gen_exp,
        },
        "cost_breakdown": {
            "flights": costs["flights"],
            "hotels": costs["hotels"],
            "activities": costs["activities"],
            "general_expenses": gen_exp,
            "total": total_spent,
            "budget": budget,
            "remaining": remaining,
            "within_budget": budget_ok,
        },
    }

    return {
        "budget_remaining": remaining,
        "budget_ok": budget_ok,
        "final_itinerary": final_itinerary,
        "next_node": "END",
        "agent_log": log,
    }
