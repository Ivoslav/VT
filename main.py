from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import requests
import math

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

VARNA_TRAFFIC_URL = "https://varnatraffic.com/Ajax/BusTalk"

# --- ДАННИ ЗА МАРШРУТИТЕ ---
ROUTES = {
    "148": {
        "color": "#ff4757",
        "stops": [
            {"name": "Почивка", "lat": 43.2141, "lon": 27.9472},
            {"name": "Студентска", "lat": 43.2180, "lon": 27.9357},
            {"name": "Явор", "lat": 43.2178, "lon": 27.9275},
            {"name": "Акациите", "lat": 43.2125, "lon": 27.9235},
            {"name": "Севастопол", "lat": 43.2062, "lon": 27.9188},
            {"name": "Катедралата", "lat": 43.2045, "lon": 27.9100}
        ]
    },
    "409": {
        "color": "#5352ed",
        "stops": [
            {"name": "Делфинариума", "lat": 43.2135, "lon": 27.9405},
            {"name": "Спортна зала", "lat": 43.2098, "lon": 27.9285},
            {"name": "Севастопол", "lat": 43.2062, "lon": 27.9188},
            {"name": "Катедралата", "lat": 43.2045, "lon": 27.9100},
            {"name": "Автогара", "lat": 43.2183, "lon": 27.8966}
        ]
    }
}

# --- ПОДГОТОВКА ПРИ СТАРТ ---
def enrich_routes():
    """Изтегля реалните пътища между спирките от OSRM"""
    print("🛣️ Зареждам пътищата...")
    for line_id, data in ROUTES.items():
        stops = data["stops"]
        for i in range(len(stops) - 1):
            s1, s2 = stops[i], stops[i+1]
            try:
                url = f"http://router.project-osrm.org/route/v1/driving/{s1['lon']},{s1['lat']};{s2['lon']},{s2['lat']}?overview=full&geometries=geojson"
                r = requests.get(url).json()
                coords = r["routes"][0]["geometry"]["coordinates"]
                s1["path_to_next"] = [[c[1], c[0]] for c in coords]
            except:
                s1["path_to_next"] = [[s1['lat'], s1['lon']], [s2['lat'], s2['lon']]]
    print("✅ Готово!")

enrich_routes()

def calculate_straight_distance(lat1, lon1, lat2, lon2):
    R = 6371000
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    a = math.sin(math.radians(lat2 - lat1)/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(math.radians(lon2 - lon1)/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))

# --- ДЪРПАНЕ НА ДАННИ ОТ ВАРНА ТРАФИК ---
def get_real_bus_data():
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)',
            'X-Requested-With': 'XMLHttpRequest',
            'Referer': 'https://varnatraffic.com/'
        }
        r = requests.get(VARNA_TRAFFIC_URL, headers=headers, timeout=3)
        if r.status_code == 200:
            return r.json()
    except Exception as e:
        print("Варна Трафик не отговаря, минаваме на симулация.")
    return None

# Резервна симулация, ако ни блокират
sim_time = 0.0
def get_simulated_bus_pos(line_id):
    global sim_time
    sim_time += 0.05
    stops = ROUTES[line_id]["stops"]
    if sim_time >= len(stops) - 1: sim_time = 0.0
    idx = int(sim_time)
    s1, s2 = stops[idx], stops[min(idx+1, len(stops)-1)]
    t = sim_time - idx
    return s1["lat"] + t * (s2["lat"] - s1["lat"]), s1["lon"] + t * (s2["lon"] - s1["lon"])

# --- API ENDPOINTS ---
@app.get("/api/routes_data")
def get_routes_data():
    return ROUTES

@app.get("/api/buses")
def get_buses():
    raw_data = get_real_bus_data()
    active_buses = {}
    
    # Опитваме с ИСТИНСКИ данни
    if raw_data and 'live' in raw_data:
        for bus in raw_data['live']:
            line_id = str(bus.get('li'))
            if line_id in ROUTES:
                active_buses[line_id] = {
                    "lat": float(bus.get('la')),
                    "lon": float(bus.get('lo')),
                    "color": ROUTES[line_id]["color"]
                }
    
    # Ако няма истински, пускаме симулацията, за да има движение
    if not active_buses:
        for line_id, data in ROUTES.items():
            lat, lon = get_simulated_bus_pos(line_id)
            active_buses[line_id] = {"lat": lat, "lon": lon, "color": data["color"]}
            
    return active_buses

@app.get("/api/navigation")
def get_navigation(u_lat: float, u_lon: float, line_id: str):
    stops = ROUTES[line_id]["stops"]
    # Намираме най-близката спирка
    target_stop = min(stops, key=lambda s: calculate_straight_distance(u_lat, u_lon, s["lat"], s["lon"]))
    
    # Взимаме пътя по улиците
    url = f"http://router.project-osrm.org/route/v1/foot/{u_lon},{u_lat};{target_stop['lon']},{target_stop['lat']}?overview=full&geometries=geojson"
    try:
        r = requests.get(url).json()
        dist = r["routes"][0]["distance"]
        path = [[c[1], c[0]] for c in r["routes"][0]["geometry"]["coordinates"]]
    except:
        dist = calculate_straight_distance(u_lat, u_lon, target_stop["lat"], target_stop["lon"])
        path = [[u_lat, u_lon], [target_stop['lat'], target_stop['lon']]]

    return {
        "stop_name": target_stop["name"], 
        "distance": dist, 
        "path": path,
        "target_stop_coords": [target_stop["lat"], target_stop["lon"]]
    }