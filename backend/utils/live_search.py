import os
import httpx
import json
import re
from html.parser import HTMLParser
from typing import List, Dict, Any
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

class DDGHTMLParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.results = []
        self.current_result = {}
        self.in_title = False
        self.in_snippet = False
        self.temp_title = ""
        self.temp_snippet = ""
        self.temp_url = ""

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        cls = attrs_dict.get("class", "")
        if tag == "a" and "result__a" in cls:
            self.in_title = True
            self.temp_title = ""
            if "href" in attrs_dict:
                self.temp_url = attrs_dict["href"]
        elif tag == "a" and "result__snippet" in cls:
            self.in_snippet = True
            self.temp_snippet = ""
        elif tag == "div" and "result__snippet" in cls:
            self.in_snippet = True
            self.temp_snippet = ""

    def handle_endtag(self, tag):
        if tag == "a" and self.in_title:
            self.in_title = False
            self.current_result["title"] = self.temp_title.strip()
            # Clean up redirect URLs if any
            url = self.temp_url.strip()
            if "uddg=" in url:
                m = re.search(r"uddg=([^&]+)", url)
                if m:
                    import urllib.parse
                    url = urllib.parse.unquote(m.group(1))
            self.current_result["url"] = url
        elif (tag == "a" or tag == "div") and self.in_snippet:
            self.in_snippet = False
            self.current_result["snippet"] = self.temp_snippet.strip()
            self.results.append(self.current_result)
            self.current_result = {}

    def handle_data(self, data):
        if self.in_title:
            self.temp_title += data
        elif self.in_snippet:
            self.temp_snippet += data

def search_duckduckgo(query: str) -> List[Dict[str, str]]:
    url = "https://html.duckduckgo.com/html/"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    
    try:
        with httpx.Client(timeout=15, follow_redirects=True) as client:
            resp = client.post(url, data={"q": query}, headers=headers)
            if resp.status_code != 200:
                print(f"[DDG Error] Status code: {resp.status_code}")
                return []
            
            parser = DDGHTMLParser()
            parser.feed(resp.text)
            return parser.results[:8] # return top 8 results
    except Exception as e:
        print(f"[DDG Error] Exception: {e}")
        return []

def parse_with_llm(results: List[Dict[str, str]], system_prompt: str, user_prompt: str) -> List[Dict[str, Any]]:
    if not results:
        return []
    
    # Format the search results as a text block
    search_context = ""
    for idx, r in enumerate(results):
        search_context += f"Result #{idx+1}:\nTitle: {r.get('title')}\nURL: {r.get('url')}\nSnippet: {r.get('snippet')}\n\n"
    
    api_key = os.getenv("DEEPSEEK_API_KEY", "")
    base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
    model = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
    
    if not api_key:
        print("[LLM Parser Error] DEEPSEEK_API_KEY not found in environment.")
        return []
        
    client = OpenAI(api_key=api_key, base_url=base_url)
    
    full_prompt = f"{user_prompt}\n\nSearch Results Context:\n{search_context}"
    
    try:
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": full_prompt}
            ],
            temperature=0,
            max_tokens=1500,
            timeout=12.0,
        )
        
        raw_content = response.choices[0].message.content.strip()
        # Clean json code block fences if returned
        raw_content = re.sub(r"```(?:json)?", "", raw_content).strip().rstrip("```").strip()
        
        parsed = json.loads(raw_content)
        if isinstance(parsed, list):
            return parsed
        elif isinstance(parsed, dict) and "data" in parsed:
            return parsed["data"]
        return []
    except Exception as e:
        print(f"[LLM Parser Error] Exception: {e}")
        return []

# ── Flight Scraper ───────────────────────────────────────────────────────────
def _ensure_round_trip_pricing(origin: str, destination: str, flights: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    o = origin.lower()
    d = destination.lower()
    
    asia_aus = ["tokyo", "kyoto", "osaka", "seoul", "sydney", "singapore", "bangkok", "bali", "maldives", "islamabad", "karachi", "lahore", "delhi", "mumbai"]
    americas = ["new york", "nyc", "miami", "las vegas", "cancun"]
    europe_me = ["london", "paris", "barcelona", "dubai", "rome", "amsterdam", "istanbul", "lisbon", "prague", "santorini", "cape town", "marrakech"]
    
    is_o_asia = any(x in o for x in asia_aus)
    is_d_asia = any(x in d for x in asia_aus)
    is_o_americas = any(x in o for x in americas)
    is_d_americas = any(x in d for x in americas)
    is_o_europe = any(x in o for x in europe_me)
    is_d_europe = any(x in d for x in europe_me)
    
    # Intercontinental routes
    is_intercontinental = False
    if (is_o_asia and (is_d_americas or is_d_europe)) or (is_d_asia and (is_o_americas or is_o_europe)):
        is_intercontinental = True
    elif (is_o_americas and is_d_europe) or (is_d_americas and is_o_europe):
        is_intercontinental = True
        
    for f in flights:
        price = f.get("price_usd", 0.0)
        # Intercontinental round-trip is never under $600 USD. If so, it is one-way, double it!
        if is_intercontinental:
            if price < 600.0:
                print(f"[Scraper Warning] Intercontinental flight price ${price} is too low for round-trip. Multiplying by 2.")
                f["price_usd"] = price * 2.0
        else:
            # Medium-haul is never under $200 USD round-trip. If so, double it!
            if price < 200.0:
                print(f"[Scraper Warning] Flight price ${price} is too low for round-trip. Multiplying by 2.")
                f["price_usd"] = price * 2.0
                
    return flights


def get_live_flights(origin: str, destination: str, departure_date: str, return_date: str) -> List[Dict[str, Any]]:
    print(f"[Scraper] Live flight search from {origin} to {destination} ({departure_date} to {return_date})...")
    query = f"round trip flights from {origin} to {destination} departure {departure_date} return {return_date} Skyscanner Expedia price USD"
    results = search_duckduckgo(query)
    
    system_prompt = "You are a precise flight data parser. Parse search results and output ONLY a JSON array."
    user_prompt = f"""
Find round-trip flight options from {origin} to {destination} and back from the search results.
Return a JSON array of up to 4 real flight options.

CRITICAL PRICING REQUIREMENT:
The price_usd field MUST represent the TOTAL ROUND-TRIP price (outbound + return segments).
Most search snippets display starting one-way prices (e.g., "flights from $450" or "$450 one-way").
If the snippet price is marked as "one-way", or if the snippet does not explicitly mention "round-trip / return" for that price, you MUST assume it is a one-way price and multiply it by 2 to get the correct total round-trip price.

Each flight object MUST have these exact fields:
- "airline": Name of the outbound airline (e.g. "Emirates", "Delta", "Qatar Airways", "Lufthansa", etc.)
- "flight_number": Outbound flight code/number (e.g. "EK-123")
- "departure": Outbound departure time format "HH:MM" (e.g. "08:30" or "22:10")
- "arrival": Outbound arrival time format "HH:MM" or "HH:MM+1" (e.g. "14:45" or "06:55+1")
- "duration": Outbound flight duration string (e.g. "6h 15m" or "8h 45m")
- "stops": Outbound flight stops as integer (0 for direct, 1, 2, etc.)
- "price_usd": Real total round-trip price per person in USD (as a float, e.g. 980.0). Do not include any dollar sign. Ensure this is the round-trip price, not one-way.
- "cabin_class": "Economy" or "Business" depending on the search snippet (default to "Economy")
- "return_airline": Name of the return airline (e.g. "Emirates", "Delta", etc.)
- "return_flight_number": Return flight code/number (e.g. "EK-124")
- "return_departure": Return departure time format "HH:MM" (e.g. "16:20" or "10:15")
- "return_arrival": Return arrival time format "HH:MM" or "HH:MM+1" (e.g. "22:45" or "15:30")
- "return_duration": Return flight duration string (e.g. "6h 25m" or "9h 15m")
- "return_stops": Return flight stops as integer (0, 1, 2, etc.)
- "source_name": Exact name of the site this option was found on (e.g. "Skyscanner")
- "source_url": The exact result URL from the search context matches this option

Output ONLY the JSON list, no markdown, no other text.
"""
    parsed = parse_with_llm(results, system_prompt, user_prompt)
    if not parsed:
        print("[Scraper] Flight search failed or returned nothing. Using baseline defaults.")
        parsed = [
            {"airline": "Emirates", "flight_number": "EK-512", "departure": "08:30", "arrival": "14:45",
             "duration": "6h 15m", "stops": 0, "price_usd": 820.0, "cabin_class": "Economy",
             "return_airline": "Emirates", "return_flight_number": "EK-513", "return_departure": "16:20", "return_arrival": "22:45",
             "return_duration": "6h 25m", "return_stops": 0,
             "source_name": "Skyscanner (Fallback)", "source_url": "https://www.skyscanner.net"},
            {"airline": "Qatar Airways", "flight_number": "QR-841", "departure": "22:10", "arrival": "06:55+1",
             "duration": "8h 45m", "stops": 1, "price_usd": 690.0, "cabin_class": "Economy",
             "return_airline": "Qatar Airways", "return_flight_number": "QR-842", "return_departure": "12:15", "return_arrival": "21:30",
             "return_duration": "9h 15m", "return_stops": 1,
             "source_name": "Skyscanner (Fallback)", "source_url": "https://www.skyscanner.net"},
            {"airline": "Turkish Airlines", "flight_number": "TK-009", "departure": "11:20", "arrival": "19:35",
             "duration": "8h 15m", "stops": 1, "price_usd": 610.0, "cabin_class": "Economy",
             "return_airline": "Turkish Airlines", "return_flight_number": "TK-010", "return_departure": "09:40", "return_arrival": "18:15",
             "return_duration": "8h 35m", "return_stops": 1,
             "source_name": "Skyscanner (Fallback)", "source_url": "https://www.skyscanner.net"}
        ]
    
    # Ensure source fields and return fields exist in all objects
    for p in parsed:
        if "source_name" not in p:
            p["source_name"] = "Skyscanner"
        if "source_url" not in p:
            p["source_url"] = "https://www.skyscanner.net"
        if "return_airline" not in p:
            p["return_airline"] = p["airline"]
        if "return_flight_number" not in p:
            p["return_flight_number"] = p["flight_number"] + "R"
        if "return_departure" not in p:
            p["return_departure"] = p["departure"]
        if "return_arrival" not in p:
            p["return_arrival"] = p["arrival"]
        if "return_duration" not in p:
            p["return_duration"] = p["duration"]
        if "return_stops" not in p:
            p["return_stops"] = p["stops"]
            
    # Apply python sanity check to ensure prices are actually round-trip
    parsed = _ensure_round_trip_pricing(origin, destination, parsed)
    
    return parsed

# ── Hotel Scraper ───────────────────────────────────────────────────────────
def get_live_hotels(destination: str, departure_date: str, return_date: str) -> List[Dict[str, Any]]:
    print(f"[Scraper] Live hotel search for {destination} ({departure_date} to {return_date})...")
    query = f"hotels in {destination} check-in {departure_date} check-out {return_date} price per night Booking.com TripAdvisor"
    results = search_duckduckgo(query)
    
    system_prompt = "You are a precise hotel data parser. Parse search results and output ONLY a JSON array."
    user_prompt = f"""
Find hotel options in "{destination}" from the search results.
Return a JSON array of up to 4 real hotels.
Each hotel object MUST have these exact fields:
- "name": Name of the hotel (e.g. "Grand Hyatt", "The Urban Boutique")
- "stars": Number of stars as integer (between 1 and 5, default to 3 if unknown)
- "location": Neighborhood or location description (e.g., "City Center", "Downtown")
- "price_per_night_usd": Cost per night in USD (as a float, e.g. 150.0). Do not include any dollar sign.
- "amenities": A list of strings of typical amenities found in the snippet or standard for this hotel (e.g. ["WiFi", "Pool", "Gym", "Breakfast"])
- "vibe_tags": A list of lowercase tags representing the style/vibe of the hotel (e.g., ["luxury", "boutique", "modern", "budget", "romantic", "backpacking", "family-friendly", "zen"])
- "rating": Guest rating out of 10 (as a float, e.g. 8.7). Default to 8.0 if unknown.
- "source_name": Exact name of the site this option was found on (e.g. "Booking.com", "TripAdvisor", "Agoda")
- "source_url": The exact result URL from the search context matches this option

Output ONLY the JSON list, no markdown, no other text.
"""
    parsed = parse_with_llm(results, system_prompt, user_prompt)
    if not parsed:
        print("[Scraper] Hotel search failed or returned nothing. Using baseline defaults.")
        parsed = [
            {"name": "Grand Meridian Hotel", "stars": 4, "location": "City Center",
             "price_per_night_usd": 180.0, "amenities": ["WiFi", "Pool", "Gym", "Breakfast"],
             "vibe_tags": ["modern", "comfort"], "rating": 8.4,
             "source_name": "Booking.com (Fallback)", "source_url": "https://www.booking.com"},
            {"name": "The Urban Boutique", "stars": 4, "location": "Arts District",
             "price_per_night_usd": 220.0, "amenities": ["WiFi", "Rooftop Bar", "Spa"],
             "vibe_tags": ["boutique", "modern", "trendy"], "rating": 9.0,
             "source_name": "Booking.com (Fallback)", "source_url": "https://www.booking.com"},
            {"name": "Backpacker's Haven", "stars": 2, "location": "Old Town",
             "price_per_night_usd": 45.0, "amenities": ["WiFi", "Shared Kitchen"],
             "vibe_tags": ["backpacking", "budget"], "rating": 7.8,
             "source_name": "Booking.com (Fallback)", "source_url": "https://www.booking.com"}
        ]
    # Ensure source fields exist in all objects
    for p in parsed:
        if "source_name" not in p:
            p["source_name"] = "Booking.com"
        if "source_url" not in p:
            p["source_url"] = "https://www.booking.com"
    return parsed

# ── Activity Scraper ───────────────────────────────────────────────────────────
def get_live_activities(destination: str) -> List[Dict[str, Any]]:
    print(f"[Scraper] Live activity search for {destination}...")
    query = f"top attractions things to do in {destination} Viator TripAdvisor price USD"
    results = search_duckduckgo(query)
    
    system_prompt = "You are a precise activity data parser. Parse search results and output ONLY a JSON array."
    user_prompt = f"""
Find interesting tours, tickets, attractions, or activities in "{destination}" from the search results.
Return a JSON array of up to 6 real activities.
Each activity object MUST have these exact fields:
- "name": Name of the activity/attraction (e.g., "Eiffel Tower Skip-the-Line Ticket", "teamLab Borderless Ticket")
- "category": Activity category (e.g., "Culture", "Art & Culture", "Adventure", "Food & Drink", "Leisure", "Entertainment")
- "duration_hours": Duration in hours as float (e.g. 3.5)
- "price_usd": Cost in USD per person (as a float, e.g. 35.0). Use 0.0 for free activities. Do not include any dollar sign.
- "description": Short 1-2 sentence description of what the activity entails.
- "day": A recommended day index as an integer (between 1 and 5). Try to distribute them.
- "source_name": Exact name of the site this option was found on (e.g. "Viator", "TripAdvisor", "GetYourGuide")
- "source_url": The exact result URL from the search context matches this option

Output ONLY the JSON list, no markdown, no other text.
"""
    parsed = parse_with_llm(results, system_prompt, user_prompt)
    if not parsed:
        print("[Scraper] Activity search failed or returned nothing. Using baseline defaults.")
        parsed = [
            {"name": "City Walking Tour", "category": "Culture", "duration_hours": 3.0,
             "price_usd": 25.0, "description": "Guided walking tour through the historic center.", "day": 1,
             "source_name": "Viator (Fallback)", "source_url": "https://www.viator.com"},
            {"name": "Local Food Market Visit", "category": "Food & Drink", "duration_hours": 2.0,
             "price_usd": 15.0, "description": "Explore local flavors at the famous city market.", "day": 2,
             "source_name": "Viator (Fallback)", "source_url": "https://www.viator.com"},
            {"name": "Museum of Modern Art", "category": "Art & Culture", "duration_hours": 3.0,
             "price_usd": 20.0, "description": "World-class modern art collections.", "day": 3,
             "source_name": "Viator (Fallback)", "source_url": "https://www.viator.com"}
        ]
    # Ensure source fields exist in all objects
    for p in parsed:
        if "source_name" not in p:
            p["source_name"] = "Viator"
        if "source_url" not in p:
            p["source_url"] = "https://www.viator.com"
    return parsed

# ── Vibe Scoring Helper ──────────────────────────────────────────────────────
def score_hotel_for_vibe(hotel: dict, vibe: str) -> float:
    vibe_words = set(vibe.lower().replace(",", " ").replace("-", " ").split())
    hotel_tags = set(t.lower().replace("-", " ") for t in hotel.get("vibe_tags", []))
    matches = vibe_words & hotel_tags
    if not matches:
        return 0.3
    return min(1.0, 0.3 + (len(matches) / max(len(vibe_words), 1)) * 0.7)
