import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from utils.live_search import get_live_flights

res = get_live_flights("London", "Tokyo", "2026-07-20", "2026-07-26")
print("RESULTS:")
import pprint
pprint.pprint(res)
