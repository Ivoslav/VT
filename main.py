from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import requests
import math
import time
import re
import urllib.parse

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Глобална база данни, която ще се напълни сама
ALL_ROUTES = {}
HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    'X-Requested-With': 'XMLHttpRequest',
    'Referer': 'https://varnatraffic.com/'
}

def fetch_all_varna_data():
    """ Зареждане на линиите чрез твоя проверен списък """
    global ALL_ROUTES
    print("\n--------------------------------------------------")
    print("🚀 СТАРТ: Зареждане на Златния списък с линии...")
    print("--------------------------------------------------")
    
    # Твоят проверен списък (включващ кирилица)
    unique_lines = ["13", "14", "17", "18", "1018", "20", "31", "46", "109", "148", "219", "409"]
    print(f"✅ Намерени {len(unique_lines)} линии: {', '.join(unique_lines)}")

    try:
        # За всяка намерена линия дърпаме спирките
        for line_id in unique_lines:
            print(f"📡 Извличане на Линия {line_id}...", end=" ", flush=True)
            
            # Кодираме кирилицата (напр. "18а" става "18%D0%B0"), за да не гръмне сървърът им
            safe_line_id = urllib.parse.quote(line_id)
            state_url = f"https://varnatraffic.com/Ajax/GetLineState?line={safe_line_id}&direction=0"
            
            try:
                state_res = requests.get(state_url, headers=HEADERS, timeout=5)
                if state_res.status_code == 200:
                    state_data = state_res.json()
                    
                    stops = []
                    for station in state_data.get("stations", []):
                        stops.append({
                            "name": station["text"],
                            "lat": station["position"]["lat"],
                            "lon": station["position"]["lon"]
                        })
                    
                    # Създаваме прави линии между спирките
                    for i in range(len(stops)-1):
                        stops[i]["path_to_next"] = [[stops[i]["lat"], stops[i]["lon"]], [stops[i+1]["lat"], stops[i+1]["lon"]]]
                    
                    if stops:
                        color_hash = sum(ord(c) for c in line_id) * 50
                        color = f"#{color_hash % 255:02x}{(color_hash * 2) % 255:02x}{(color_hash * 3) % 255:02x}"
                        
                        ALL_ROUTES[line_id] = {
                            "name": line_id,
                            "color": color,
                            "stops": stops
                        }
                        print(f"ОК ({len(stops)} спирки)")
                    else:
                        print("Празно")
                else:
                    print(f"Грешка {state_res.status_code}")
                
                time.sleep(0.2)
                
            except Exception as e:
                print(f"ГРЕШКА: {e}")

        print("\n✅ Всички данни са заредени! Системата е готова.")
        print("--------------------------------------------------\n")
        
    except Exception as e:
        print(f"❌ КРИТИЧНА ГРЕШКА при старт: {e}")

# Пускаме паяка при стартиране на сървъра
@app.on_event("startup")
async def startup_event():
    fetch_all_varna_data()

@app.get("/api/lines")
def get_lines_list():
    return [{"id": k, "name": v["name"]} for k, v in ALL_ROUTES.items()]

@app.get("/api/routes_data")
def get_routes_data():
    return ALL_ROUTES

@app.get("/api/buses")
def get_buses():
    try:
        r = requests.get("https://varnatraffic.com/Ajax/BusTalk", headers=HEADERS, timeout=5)
        data = r.json()
        
        active_buses = {}
        if data and 'live' in data:
            for bus in data['live']:
                line_id = str(bus.get('li'))
                if line_id in ALL_ROUTES or any(v['name'] == line_id for v in ALL_ROUTES.values()):
                    actual_id = line_id
                    for k,v in ALL_ROUTES.items():
                        if v['name'] == line_id: actual_id = k
                    
                    bus_dev = bus.get('v', bus.get('li'))
                    active_buses[bus_dev] = {
                        "lat": float(bus.get('la')),
                        "lon": float(bus.get('lo')),
                        "color": ALL_ROUTES.get(actual_id, {"color": "#636e72"})["color"],
                        "line": line_id
                    }
            return {"status": "LIVE", "buses": active_buses}
    except Exception as e:
        pass
    
    return {"status": "OFFLINE", "buses": {}}

@app.get("/api/navigation")
def get_navigation(u_lat: float, u_lon: float, line_id: str):
    if line_id not in ALL_ROUTES:
        return {"error": "Line not found"}
        
    stops = ALL_ROUTES[line_id]["stops"]
    target_stop = min(stops, key=lambda s: math.sqrt((u_lat-s["lat"])**2 + (u_lon-s["lon"])**2))
    
    url = f"http://router.project-osrm.org/route/v1/foot/{u_lon},{u_lat};{target_stop['lon']},{target_stop['lat']}?overview=full&geometries=geojson"
    try:
        r = requests.get(url, timeout=5).json()
        return {
            "stop_name": target_stop["name"],
            "distance": r["routes"][0]["distance"],
            "path": [[c[1], c[0]] for c in r["routes"][0]["geometry"]["coordinates"]],
            "target_stop_coords": [target_stop["lat"], target_stop["lon"]]
        }
    except:
        return {"stop_name": target_stop["name"], "distance": 0, "path": [], "target_stop_coords": [target_stop["lat"], target_stop["lon"]]}