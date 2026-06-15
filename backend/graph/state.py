"""
RoamBud LangGraph State Schema
Defines the shared state object that flows through all agent nodes.
"""
from typing import TypedDict, Optional, List


class UserPreferences(TypedDict):
    destination: str
    departure_date: str       # YYYY-MM-DD
    return_date: str          # YYYY-MM-DD
    duration_days: int
    style_vibe: str
    origin_city: Optional[str]
    preferences_confirmed: Optional[bool]
    cabin_class: Optional[str]
    hotel_stars: Optional[int]


class FlightOption(TypedDict):
    airline: str
    flight_number: str
    departure: str
    arrival: str
    duration: str
    stops: int
    price_usd: float
    cabin_class: str
    return_airline: Optional[str]
    return_flight_number: Optional[str]
    return_departure: Optional[str]
    return_arrival: Optional[str]
    return_duration: Optional[str]
    return_stops: Optional[int]


class HotelOption(TypedDict):
    name: str
    stars: int
    location: str
    price_per_night_usd: float
    total_price_usd: float
    amenities: List[str]
    vibe_tags: List[str]
    rating: float


class Activity(TypedDict):
    name: str
    category: str
    duration_hours: float
    price_usd: float
    description: str
    day: int


class CurrentCosts(TypedDict):
    flights: float
    hotels: float
    activities: float
    general_expenses: float
    food_per_day: float
    taxi_per_day: float


class RoamBudState(TypedDict):
    # Core inputs
    raw_user_input: str
    user_preferences: Optional[UserPreferences]
    total_budget: float

    # Routing
    next_node: str
    iteration_count: int

    # Agent outputs
    flight_options: Optional[List[FlightOption]]
    flight_itinerary: Optional[FlightOption]
    hotel_options: Optional[List[HotelOption]]
    hotel_itinerary: Optional[HotelOption]
    activity_options: Optional[List[Activity]]
    activity_itinerary: Optional[List[Activity]]

    # Costs
    current_costs: CurrentCosts
    budget_remaining: float
    budget_ok: bool

    # Metadata
    supervisor_notes: str
    agent_log: List[str]
    final_itinerary: Optional[dict]
    error: Optional[str]

    # Sequential clarification flow
    clarification_step: Optional[int]   # 0=not started, 1-6=question index, 7=all done
    collected_answers: Optional[dict]   # accumulates partial answers across turns
