import asyncio
import websockets
import json
import requests
import math
import time
import urllib.parse
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Глобална памет
ALL_ROUTES = {}
ACTIVE_BUSES = {} # Тук ще държим винаги най-пресните координати!
LINE_SHAPES_CACHE = {} # Тук ще помним начертаните пътища по улиците

# 🕵️‍♂️ РЕЧНИК ЗА РАЗКОДИРАНЕ НА ЛИНИИТЕ
LINE_DICTIONARY = {
    # --- Потвърдени двойни/множествени кодове ---
    "TASRUD_61": "31", "TASRUD_62": "31",
    "TASRUD_20": "109", "TASRUD_21": "109",
    "TASRUD_148": "148", "TASRUD_149": "148", "TASRUD_48": "148", "TASRUD_23": "148",
    "TASRUD_409": "409", "TASRUD_410": "409", "TASRUD_09": "409", "TASRUD_81": "409",
    "TASRUD_67": "209", "TASRUD_64": "209",

    # --- Единични потвърдени ---
    "TASRUD_5": "9",
    "TASRUD_6": "12",
    "TASRUD_7": "14",
    "TASRUD_17": "41",
    "TASRUD_24": "82",
    "TASRUD_25": "83",
    "TASRUD_53": "10",
    "TASRUD_59": "18",
    "TASRUD_60": "7",
    "TASRUD_76": "17",

    # --- НОВИТЕ ОТ ДНЕС ---
    "TASRUD_27": "88",
    "TASRUD_15": "36",
    "TASRUD_79": "48",
    "TASRUD_28": "55",
    "TASRUD_58": "118",

    # --- ЗА ПРОВЕРКА (Мистерията с 20 и 22) ---
    "TASRUD_12": "20", 
    "TASRUD_13": "20", 
}

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    'X-Requested-With': 'XMLHttpRequest',
    'Referer': 'https://varnatraffic.com/'
}

# ---------------------------------------------------------
# 1. СТАТИЧНИ ДАННИ (За чертане на пътищата)
# ---------------------------------------------------------
def fetch_all_varna_data():
    """ Зареждаме спирките от стария сайт, за да начертаем картата """
    global ALL_ROUTES
    print("\n--------------------------------------------------")
    print("🗺️ [КАРТА] СТАРТ: Зареждане на Златния списък със спирки...")
    print("--------------------------------------------------")
    
    unique_lines = ["13", "14", "17", "18", "1018", "20", "31", "46", "109", "148", "219", "409"]
    
    try:
        for line_id in unique_lines:
            print(f"📡 [КАРТА] Извличане на Линия {line_id}...", end=" ", flush=True)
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
        print("--------------------------------------------------\n")
    except Exception as e:
        print(f"❌ [КАРТА] КРИТИЧНА ГРЕШКА при старт: {e}")

# ---------------------------------------------------------
# 2. НОВИЯТ ДВИГАТЕЛ: WebSocket Слушател (Заден фон)
# ---------------------------------------------------------
async def listen_to_livetransport():
    uri = "wss://api.livetransport.eu/varna"
    headers = {
        "Origin": "https://livetransport.eu",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
    }
    
    global ACTIVE_BUSES
    
    # Безкраен цикъл за автоматично рестартиране при падане на връзката
    while True:
        print(f"\n🔌 [СОКЕТ] Опит за отваряне на връзка към {uri}...")
        try:
            async with websockets.connect(uri, additional_headers=headers) as websocket:
                print("✅ [СОКЕТ] Връзката е УСПЕШНА! Започваме да смучем данни...")
                
                # Докато връзката е жива, чакаме нови пакети
                while True:
                    message = await websocket.recv()
                    data = json.loads(message)
                    
                    print(f"📥 [СОКЕТ] Нов пакет! Обработвам {len(data)} машини по улиците...")
                    
                    new_buses = {}
                    for item in data:
                        try:
                            bus_id = str(item[0]) # ID на рейса
                            bus_type = item[1]    # 'bus' или 'trolley'
                            internal_line = item[2] # напр. TASRUD_61
                            
                            # Вземаме координатите
                            lat = float(item[6][0])
                            lon = float(item[6][1])
                            
                            # Вземаме азимут и скорост (ако ги има)
                            azimuth = int(item[7]) if len(item) > 7 else 0
                            speed = int(item[8]) if len(item) > 8 else 0
                            
                            # 🕵️‍♂️ ПРЕВОД ЧРЕЗ РЕЧНИКА
                            # Ако кодът (напр. TASRUD_61) е в речника ни, го превеждаме на "148".
                            # Ако го нямаме още, му слагаме едно ❓ пред цифрата, за да знаем, че го търсим!
                            if internal_line in LINE_DICTIONARY:
                                display_name = LINE_DICTIONARY[internal_line]
                            else:
                                display_name = internal_line.replace("TASRUD_", "❓") 
                            
                            # Оцветяваме ги: Сини за автобус, Червени за тролей
                            color = "#0984e3" if bus_type == "bus" else "#d63031"
                            
                            new_buses[bus_id] = {
                                "lat": lat,
                                "lon": lon,
                                "line": display_name,
                                "type": bus_type,
                                "azimuth": azimuth,
                                "speed": speed,
                                "color": color
                            }
                        except Exception as e:
                            print(f"⚠️ [СОКЕТ] Грешка при парсване на машина {item}: {e}")
                            
                    # Записваме новите данни в паметта
                    ACTIVE_BUSES = new_buses
                    print(f"🔄 [СОКЕТ] Глобалната памет е обновена с {len(ACTIVE_BUSES)} живи координати.")
                    
        except websockets.exceptions.ConnectionClosed as e:
            print(f"⚠️ [СОКЕТ] Сървърът затвори връзката (Ping/Pong Timeout). Код: {e}")
        except Exception as e:
            print(f"❌ [СОКЕТ] Фатален срив: {e}")
            
        print("⏳ [СОКЕТ] Изчаквам 5 секунди преди нов опит за свързване...")
        await asyncio.sleep(5)

# ---------------------------------------------------------
# 3. СТАРТИРАНЕ И API (Комуникация с браузъра)
# ---------------------------------------------------------
@app.on_event("startup")
async def startup_event():
    fetch_all_varna_data()
    # Пускаме сокета да работи на заден фон, без да блокира сървъра!
    asyncio.create_task(listen_to_livetransport())

@app.get("/api/lines")
def get_lines_list():
    return [{"id": k, "name": v["name"]} for k, v in ALL_ROUTES.items()]

@app.get("/api/routes_data")
def get_routes_data():
    return ALL_ROUTES

@app.get("/api/buses")
def get_buses():
    """ Фронтендът вика това. Връщаме данните от паметта моментално! """
    print(f"🌐 [API] Браузърът поиска рейсове -> Връщам {len(ACTIVE_BUSES)} живи машини.")
    
    if ACTIVE_BUSES:
        return {"status": "LIVE", "buses": ACTIVE_BUSES}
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

@app.get("/api/line_shape/{line_id}")
def get_line_shape(line_id: str):
    """ Връща точния път по улиците за дадена линия """
    global LINE_SHAPES_CACHE
    
    # Ако вече сме го чертали днес, връщаме го директно за 0.001 секунди!
    if line_id in LINE_SHAPES_CACHE:
        return LINE_SHAPES_CACHE[line_id]
        
    if line_id not in ALL_ROUTES:
        return {"error": "Line not found", "path": []}
        
    stops = ALL_ROUTES[line_id]["stops"]
    if not stops:
        return {"path": []}
        
    # Сглобяваме координатите на спирките за OSRM (Ограничаваме до 99 спирки заради лимитите на API-то)
    coords = ";".join([f"{s['lon']},{s['lat']}" for s in stops[:99]])
    url = f"http://router.project-osrm.org/route/v1/driving/{coords}?overview=full&geometries=geojson"
    
    try:
        r = requests.get(url, timeout=10).json()
        if "routes" in r and r["routes"]:
            # Взимаме точния път по улиците
            path = [[c[1], c[0]] for c in r["routes"][0]["geometry"]["coordinates"]]
            color = ALL_ROUTES[line_id]["color"]
            LINE_SHAPES_CACHE[line_id] = {"path": path, "color": color}
            return LINE_SHAPES_CACHE[line_id]
    except Exception as e:
        print(f"⚠️ OSRM грешка при чертане: {e}")
        
    # Ако OSRM се срине, връщаме прави линии като резервен план
    path = [[s['lat'], s['lon']] for s in stops]
    color = ALL_ROUTES[line_id]["color"]
    LINE_SHAPES_CACHE[line_id] = {"path": path, "color": color}
    return LINE_SHAPES_CACHE[line_id]

# Казваме на сървъра да отвори index.html, когато напишеш localhost:8000
@app.get("/")
def serve_frontend():
    return FileResponse("index.html")