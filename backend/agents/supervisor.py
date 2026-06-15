"""
RoamBud Supervisor Node — Master Orchestrator
Uses DeepSeek LLM (OpenAI-compatible) for accurate NLP extraction.
Falls back to regex parsing if the API is unavailable.

Sequential onboarding: asks one question at a time across seven turns,
then launches the full scraping pipeline.
"""
import os
import re
import json
from datetime import date, timedelta
from typing import Any, Dict

from dotenv import load_dotenv

load_dotenv()

# ── DeepSeek client (OpenAI-compatible) ──────────────────────────────────────
try:
    from openai import OpenAI
    _client = OpenAI(
        api_key=os.getenv("DEEPSEEK_API_KEY", ""),
        base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1"),
    )
    _MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
    _LLM_AVAILABLE = bool(os.getenv("DEEPSEEK_API_KEY"))
except ImportError:
    _LLM_AVAILABLE = False

from graph.state import RoamBudState

TODAY = date(2026, 6, 14)

# ── Regex fallbacks ───────────────────────────────────────────────────────────

WEEKDAY_MAP = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}
MONTH_MAP = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
}
DESTINATIONS = {
    "tokyo": "Tokyo, Japan", "paris": "Paris, France",
    "barcelona": "Barcelona, Spain", "bali": "Bali, Indonesia",
    "new york": "New York, USA", "nyc": "New York, USA",
    "dubai": "Dubai, UAE", "london": "London, UK",
    "rome": "Rome, Italy", "amsterdam": "Amsterdam, Netherlands",
    "singapore": "Singapore", "sydney": "Sydney, Australia",
    "bangkok": "Bangkok, Thailand", "istanbul": "Istanbul, Turkey",
    "lisbon": "Lisbon, Portugal", "prague": "Prague, Czech Republic",
    "kyoto": "Kyoto, Japan", "osaka": "Osaka, Japan",
    "seoul": "Seoul, South Korea", "maldives": "Maldives",
    "santorini": "Santorini, Greece", "miami": "Miami, USA",
    "las vegas": "Las Vegas, USA", "cancun": "Cancun, Mexico",
    "cape town": "Cape Town, South Africa", "marrakech": "Marrakech, Morocco",
    "islamabad": "Islamabad, Pakistan", "karachi": "Karachi, Pakistan",
    "lahore": "Lahore, Pakistan", "new delhi": "New Delhi, India",
    "mumbai": "Mumbai, India",
}
VIBE_KEYWORDS = [
    "luxury", "boutique", "backpacking", "budget", "adventure", "romantic",
    "family-friendly", "modern", "aesthetic", "trendy", "artsy", "cultural",
    "wellness", "party", "nightlife", "beach", "nature", "eco", "historic",
    "minimalist", "zen", "vibrant", "cool", "hip", "upscale",
]


def _next_weekday(name: str) -> date:
    target = WEEKDAY_MAP.get(name.lower(), 4)
    days = target - TODAY.weekday()
    if days <= 0:
        days += 7
    return TODAY + timedelta(days=days)


# ── Sequential question definitions ──────────────────────────────────────────

QUESTIONS = [
    "Where are you headed? Tell me the destination city.",
    "Where will you be departing from? (Let me know if you are staying locally and don't need flights.)",
    "When are you planning to travel? (Please tell me your departure date.)",
    "How many days are you planning to stay?",
    "What is your target budget in USD?",
    "Do you prefer Economy or Business class flights?",
    "What hotel rating do you prefer — 3-star, 4-star, or 5-star?",
]


def _ask_question(step: int) -> str:
    """Return the question for the given 1-indexed step."""
    return QUESTIONS[step - 1]


# ── Answer extractors ─────────────────────────────────────────────────────────

def _extract_destination(text: str) -> str:
    t = text.lower()
    for key, full in DESTINATIONS.items():
        if key in t:
            return full
    # generic: grab a capitalised word/phrase
    m = re.search(r"\b([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?)\b", text)
    return m.group(1).strip() if m else text.strip()


def _extract_origin(text: str, default: str) -> str:
    t = text.lower()
    if any(kw in t for kw in ("local", "no flight", "staycation", "same", "here")):
        return "LOCAL"
    for key, full in DESTINATIONS.items():
        if key in t:
            return full
    m = re.search(r"\b([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?)\b", text)
    return m.group(1).strip() if m else default


def _extract_departure_date(text: str) -> str:
    """Return departure_date_str (YYYY-MM-DD)."""
    t = text.lower()
    departure = TODAY + timedelta(days=14)
    m = re.search(r"next\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)", t)
    if m:
        departure = _next_weekday(m.group(1))
    else:
        m2 = re.search(r"in\s+(\d+)\s+days?", t)
        if m2:
            departure = TODAY + timedelta(days=int(m2.group(1)))
        elif "next month" in t:
            departure = TODAY + timedelta(days=30)
        elif "tomorrow" in t:
            departure = TODAY + timedelta(days=1)
        elif "this weekend" in t:
            days = 5 - TODAY.weekday()
            departure = TODAY + timedelta(days=days if days > 0 else days + 7)
        else:
            m3 = re.search(
                r"(january|february|march|april|may|june|july|august|september|october|november|december)\s+(\d{1,2})",
                t,
            )
            if m3:
                month = MONTH_MAP[m3.group(1)]
                day = int(m3.group(2))
                yr = TODAY.year if month >= TODAY.month else TODAY.year + 1
                departure = date(yr, month, day)
            else:
                # Try finding a raw date YYYY-MM-DD
                m4 = re.search(r"\b(\d{4})[-/](\d{1,2})[-/](\d{1,2})\b", text)
                if m4:
                    try:
                        departure = date(int(m4.group(1)), int(m4.group(2)), int(m4.group(3)))
                    except ValueError:
                        pass
    return departure.isoformat()


def _extract_duration(text: str) -> int:
    """Return duration_days as an integer."""
    t = text.lower()
    m = re.search(r"(\d+)\s*(?:-\s*)?(?:days?|nights?)", t)
    if m:
        return int(m.group(1))
    
    # Try finding any single number if user replied just "5" or similar
    m_num = re.search(r"\b(\d+)\b", t)
    if m_num:
        return int(m_num.group(1))
        
    m_week = re.search(r"(\d+)\s*(?:-\s*)?weeks?", t)
    if m_week:
        return int(m_week.group(1)) * 7
        
    return 5


def _extract_budget(text: str) -> float:
    m = re.search(r"\$?\s*(\d[\d,]*\.?\d*)\s*[kK]?", text)
    if m:
        raw = re.sub(r"[^\d.]", "", m.group(0))
        if raw:
            try:
                val = float(raw)
                return val * 1000 if val < 100 else val
            except ValueError:
                pass
    return 2500.0


def _extract_cabin(text: str) -> str:
    t = text.lower()
    if "business" in t:
        return "Business"
    return "Economy"


def _extract_stars(text: str):
    m = re.search(r"\b([345])\b", text)
    if m:
        return int(m.group(1))
    t = text.lower()
    if "five" in t or "5" in t:
        return 5
    if "four" in t or "4" in t:
        return 4
    if "three" in t or "3" in t:
        return 3
    return None


# ── LLM full-parse (used only when the user provides all info at once) ────────

def _llm_parse(text: str) -> dict:
    """Use DeepSeek to extract all travel parameters from a complete message."""
    today_str = TODAY.isoformat()
    prompt = f"""You are a precise travel concierge assistant. Today's date is {today_str}.

Extract travel information from the user's message and return ONLY valid JSON with these exact fields:
{{
  "destination": "City, Country",
  "origin_city": "City, Country",
  "departure_date": "YYYY-MM-DD",
  "return_date": "YYYY-MM-DD",
  "duration_days": <integer>,
  "style_vibe": "<comma-separated vibe keywords>",
  "total_budget": <float in USD>,
  "cabin_class": "Economy" or "Business",
  "hotel_stars": <3 or 4 or 5 or null>,
  "is_complete": <true if destination, origin, dates, budget are all present; false otherwise>
}}

Rules:
- Normalize all dates to YYYY-MM-DD relative to today ({today_str})
- origin_city: if not mentioned default to "UNKNOWN"
- cabin_class: default "Economy"
- hotel_stars: null if not mentioned
- total_budget: 2500.0 if not mentioned
- duration_days: 5 if not mentioned
- Return ONLY the JSON object, no extra text

User message: "{text}"
"""
    response = _client.chat.completions.create(
        model=_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
        max_tokens=300,
        timeout=10.0,
    )
    raw = response.choices[0].message.content.strip()
    raw = re.sub(r"```(?:json)?", "", raw).strip().rstrip("```").strip()
    return json.loads(raw)


# ── Main supervisor node ──────────────────────────────────────────────────────

def supervisor_node(state: RoamBudState) -> Dict[str, Any]:
    raw = state.get("raw_user_input", "")
    log = list(state.get("agent_log", []))
    step = state.get("clarification_step") or 0
    answers = dict(state.get("collected_answers") or {})

    # ── Fast-path: user sent a rich one-liner (e.g. from hero chip) ──────────
    # Only on the very first message (step==0) and it looks like a full request.
    if step == 0:
        word_count = len(raw.split())
        rich_enough = word_count >= 5

        parsed = None
        if rich_enough and _LLM_AVAILABLE:
            try:
                parsed = _llm_parse(raw)
                if not parsed.get("is_complete"):
                    parsed = None
            except Exception as e:
                log.append(f"[Supervisor] LLM parse failed ({e}), falling back.")

        if parsed and parsed.get("is_complete"):
            # Fill in any answers the LLM found
            answers["destination"] = parsed.get("destination", "Unknown Destination")
            origin = parsed.get("origin_city", "UNKNOWN")
            answers["origin"] = origin if origin != "UNKNOWN" else state.get("user_preferences", {}).get("origin_city") if state.get("user_preferences") else "UNKNOWN"
            answers["departure_date"] = parsed.get("departure_date")
            answers["duration_days"] = parsed.get("duration_days", 5)
            answers["return_date"] = parsed.get("return_date")
            answers["budget"] = parsed.get("total_budget", 2500.0)
            answers["cabin_class"] = parsed.get("cabin_class", "Economy")
            answers["hotel_stars"] = parsed.get("hotel_stars")
            # If origin unknown, still ask — but skip to step 2
            if answers.get("origin") in (None, "UNKNOWN", "New York, USA") and not answers.get("origin_confirmed"):
                step = 1  # will fall through to process step 1 answer below using already-set destination
                # jump: destination is set, ask origin next
                next_step = 2
                log.append(f"[Supervisor] Rich one-liner, destination parsed. Asking for origin.")
                return {
                    "clarification_step": next_step,
                    "collected_answers": answers,
                    "next_node": "user_clarification",
                    "supervisor_notes": _ask_question(next_step),
                    "agent_log": log,
                    "user_preferences": None,
                }
            # Everything present — go straight to scraping
            return _build_scraping_state(answers, state, log, "DeepSeek LLM")

        # Nothing useful — start sequential onboarding
        next_step = 1
        log.append("[Supervisor] Starting sequential onboarding.")
        return {
            "clarification_step": next_step,
            "collected_answers": answers,
            "next_node": "user_clarification",
            "supervisor_notes": _ask_question(next_step),
            "agent_log": log,
            "user_preferences": None,
        }

    # ── Sequential: process the answer to the current question ───────────────
    if step == 1:
        answers["destination"] = _extract_destination(raw)
        log.append(f"[Supervisor] Q1 answer → destination: {answers['destination']}")

    elif step == 2:
        answers["origin"] = _extract_origin(raw, state.get("user_preferences", {}).get("origin_city") if state.get("user_preferences") else "Unknown")
        log.append(f"[Supervisor] Q2 answer → origin: {answers['origin']}")

    elif step == 3:
        dep = _extract_departure_date(raw)
        answers["departure_date"] = dep
        log.append(f"[Supervisor] Q3 answer → depart: {dep}")

    elif step == 4:
        dur = _extract_duration(raw)
        answers["duration_days"] = dur
        dep = answers.get("departure_date") or (TODAY + timedelta(days=14)).isoformat()
        dep_d = date.fromisoformat(dep)
        answers["return_date"] = (dep_d + timedelta(days=dur)).isoformat()
        log.append(f"[Supervisor] Q4 answer → duration: {dur} days")

    elif step == 5:
        answers["budget"] = _extract_budget(raw)
        log.append(f"[Supervisor] Q5 answer → budget: ${answers['budget']:.0f}")

    elif step == 6:
        answers["cabin_class"] = _extract_cabin(raw)
        log.append(f"[Supervisor] Q6 answer → cabin: {answers['cabin_class']}")

    elif step == 7:
        answers["hotel_stars"] = _extract_stars(raw)
        log.append(f"[Supervisor] Q7 answer → hotel_stars: {answers['hotel_stars']}")

    # ── Decide next action ────────────────────────────────────────────────────
    next_step = step + 1

    if next_step <= 7:
        # Still more questions to ask
        return {
            "clarification_step": next_step,
            "collected_answers": answers,
            "next_node": "user_clarification",
            "supervisor_notes": _ask_question(next_step),
            "agent_log": log,
            "user_preferences": state.get("user_preferences"),
        }

    # All 7 questions answered — launch scraping
    return _build_scraping_state(answers, state, log, "sequential onboarding")


# ── Helper: build the full scraping state dict ────────────────────────────────

def _build_scraping_state(answers: dict, state: RoamBudState, log: list, method: str) -> Dict[str, Any]:
    destination = answers.get("destination", "Unknown Destination")
    origin = answers.get("origin", "New York, USA")
    if not origin or origin in ("UNKNOWN", ""):
        origin = "New York, USA"

    departure = answers.get("departure_date") or (TODAY + timedelta(days=14)).isoformat()
    duration = answers.get("duration_days", 5)
    dep_d = date.fromisoformat(departure)
    return_date = answers.get("return_date") or (dep_d + timedelta(days=duration)).isoformat()
    budget = float(answers.get("budget", 2500.0))
    cabin_class = answers.get("cabin_class", "Economy")
    hotel_stars = answers.get("hotel_stars")
    vibe = answers.get("style_vibe", "standard comfort")

    needs_flights = True
    dest_clean = destination.strip().lower()
    orig_clean = origin.strip().lower()
    if (
        origin == "LOCAL"
        or dest_clean in orig_clean
        or orig_clean in dest_clean
        or orig_clean == "local"
    ):
        needs_flights = False
        log.append("[Supervisor] Local trip or same city. Skipping flights.")

    estimates = _estimate_general_expenses_with_llm(destination, vibe)
    food_per_day = estimates["food_per_day"]
    taxi_per_day = estimates["taxi_per_day"]
    gen_exp = round((food_per_day + taxi_per_day) * duration, 2)

    notes = (
        f"Parsed via {method}. Origin: {origin}. Destination: {destination}. "
        f"Budget: ${budget:.0f}. General Expenses (Food: ${food_per_day}/day, Taxi: ${taxi_per_day}/day): ${gen_exp:.0f}. "
        f"Routing to {'hotel_agent' if not needs_flights else 'flight_agent'}."
    )
    log.append(f"[Supervisor] ({method}) → {destination} | {departure} → {return_date} "
               f"| {duration}d | ${budget:.0f} | Gen Expenses: ${gen_exp:.0f} (${food_per_day + taxi_per_day:.0f}/day)")

    return {
        "user_preferences": {
            "destination": destination,
            "departure_date": departure,
            "return_date": return_date,
            "duration_days": duration,
            "style_vibe": vibe,
            "origin_city": origin,
            "cabin_class": cabin_class,
            "hotel_stars": hotel_stars,
            "preferences_confirmed": True,
        },
        "total_budget": budget,
        "current_costs": {
            "flights": 0.0,
            "hotels": 0.0,
            "activities": 0.0,
            "general_expenses": gen_exp,
            "food_per_day": food_per_day,
            "taxi_per_day": taxi_per_day
        },
        "budget_remaining": budget - gen_exp,
        "budget_ok": True,
        "flight_options": None,
        "flight_itinerary": None,
        "hotel_options": None,
        "hotel_itinerary": None,
        "activity_options": None,
        "activity_itinerary": None,
        "final_itinerary": None,
        "next_node": "hotel_agent" if not needs_flights else "flight_agent",
        "iteration_count": state.get("iteration_count", 0),
        "supervisor_notes": notes,
        "agent_log": log,
        "error": None,
        "clarification_step": 8,
        "collected_answers": answers,
    }


def _estimate_general_expenses_with_llm(destination: str, vibe: str) -> dict:
    """Use DeepSeek to estimate food and transportation costs per day dynamically."""
    if not _LLM_AVAILABLE:
        # Very simple fallback if LLM is unavailable
        return {"food_per_day": 40.0, "taxi_per_day": 20.0}

    prompt = f"""You are a travel cost estimator.
For the destination "{destination}" and a travel style/vibe of "{vibe}", estimate the average daily cost per person in USD for:
1. Food (standard three meals, snacks, drinks matching the vibe/style)
2. Local transportation (taxis, ride-sharing, or public transit/metro)

Return ONLY a valid JSON object with these exact fields:
{{
  "food_per_day": <float>,
  "taxi_per_day": <float>
}}
Do not include any extra text, markdown formatting (like ```json), or explanation.
"""
    try:
        response = _client.chat.completions.create(
            model=_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0,
            max_tokens=150,
            timeout=8.0,
        )
        raw = response.choices[0].message.content.strip()
        raw = re.sub(r"```(?:json)?", "", raw).strip().rstrip("```").strip()
        data = json.loads(raw)
        return {
            "food_per_day": float(data.get("food_per_day", 40.0)),
            "taxi_per_day": float(data.get("taxi_per_day", 20.0))
        }
    except Exception as e:
        print(f"[LLM Expense Estimator Error] Exception: {e}")
        return {"food_per_day": 40.0, "taxi_per_day": 20.0}
