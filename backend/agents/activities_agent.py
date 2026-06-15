"""
Activities Agent — Selects a day-by-day activity itinerary
within the remaining budget after flights and hotels.
"""
from typing import Any, Dict, List

from graph.state import RoamBudState
from utils.live_search import get_live_activities


def activities_agent_node(state: RoamBudState) -> Dict[str, Any]:
    prefs = state["user_preferences"]
    destination = prefs["destination"]
    duration = prefs["duration_days"]
    vibe = prefs["style_vibe"].lower()
    costs = state["current_costs"]
    budget = state["total_budget"]
    activity_budget = budget - costs["flights"] - costs["hotels"] - costs.get("general_expenses", 0.0)
    log = list(state.get("agent_log", []))

    activities = get_live_activities(destination)
    log.append(f"[Activities Agent] Activity budget: ${activity_budget:.0f} for {duration} days (after flights, hotels, & general expenses).")

    if not activities:
        log.append("[Activities Agent] Live search returned no results. Generating dynamic cached activities.")
        activities = [
            {
                "name": f"Explore central {destination}",
                "category": "Sightseeing",
                "duration_hours": 3.0,
                "price_usd": 0.0,
                "description": f"A scenic walking tour of major highlights in {destination}.",
                "day": d,
                "source_name": "Viator (Cache)",
                "source_url": "https://www.viator.com"
            }
            for d in range(1, duration + 1)
        ]

    # Prefer paid activities matching vibe; always include free ones
    VIBE_CATEGORY_MAP = {
        "adventure": ["Adventure", "Nature & Adventure", "Adventure & Sport"],
        "cultural": ["Culture & History", "Art & Culture", "Architecture"],
        "art": ["Art & Technology", "Art & Culture", "Art & Nature"],
        "food": ["Food & Drink", "Food & Culture"],
        "nightlife": ["Nightlife & Food", "Entertainment"],
        "beach": ["Leisure"],
        "luxury": ["Landmark", "Fine Dining"],
        "nature": ["Nature & Culture", "Nature & Leisure"],
    }

    preferred_categories = []
    for kw, cats in VIBE_CATEGORY_MAP.items():
        if kw in vibe:
            preferred_categories.extend(cats)

    def activity_score(a: dict) -> float:
        is_preferred = any(cat in a["category"] for cat in preferred_categories)
        in_duration = a.get("day", 1) <= duration
        if not in_duration:
            return 0.0
        base = 0.5 if is_preferred else 0.3
        if a["price_usd"] == 0:
            base += 0.1  # slight boost for free activities
        return base

    scored = sorted(activities, key=activity_score, reverse=True)

    # Select activities that fit within duration and activity budget
    selected: List[dict] = []
    spent = 0.0
    days_covered: set = set()

    for a in scored:
        day = a.get("day", len(selected) + 1)
        if day > duration:
            continue
        if spent + a["price_usd"] > activity_budget and a["price_usd"] > 0:
            continue
        selected.append(dict(a))
        spent += a["price_usd"]
        days_covered.add(day)
        if len(days_covered) >= min(duration, len(activities)):
            break

    log.append(f"[Activities Agent] Selected {len(selected)} activities. Activity spend: ${spent:.0f}")

    new_costs = dict(costs)
    new_costs["activities"] = spent

    return {
        "activity_options": activities,
        "activity_itinerary": selected,
        "current_costs": new_costs,
        "next_node": "budget_agent",
        "agent_log": log,
    }
