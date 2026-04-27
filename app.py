import streamlit as st
import folium
from streamlit_folium import st_folium
import math
import requests
import time

# --- ИНИЦИАЛИЗАЦИЯ НА СЪСТОЯНИЕТО ---
if "user_lat" not in st.session_state:
    st.session_state.user_lat = 43.2155
if "user_lon" not in st.session_state:
    st.session_state.user_lon = 27.9290
if "current_time" not in st.session_state:
    st.session_state.current_time = 4.0 # Започваме от 4-тата минута

# --- ДАННИ ЗА МАРШРУТИТЕ (Вече са няколко линии!) ---
ROUTES = {
    "148": {
        "color": "red",
        "stops": [
            {"name": "обръщач Почивка", "lat": 43.2141, "lon": 27.9472, "min": 0},
            {"name": "Студентска", "lat": 43.2180, "lon": 27.9357, "min": 3},
            {"name": "Явор", "lat": 43.2178, "lon": 27.9275, "min": 6},
            {"name": "Акациите", "lat": 43.2125, "lon": 27.9235, "min": 9},
            {"name": "Севастопол", "lat": 43.2062, "lon": 27.9188, "min": 13},
            {"name": "Катедралата", "lat": 43.2045, "lon": 27.9100, "min": 17}
        ]
    },
    "409": {
        "color": "purple",
        "stops": [
            {"name": "Делфинариума", "lat": 43.2135, "lon": 27.9405, "min": 0},
            {"name": "Спортна зала", "lat": 43.2098, "lon": 27.9285, "min": 4},
            {"name": "Севастопол", "lat": 43.2062, "lon": 27.9188, "min": 8}, # Пресича се със 148 тук
            {"name": "Катедралата", "lat": 43.2045, "lon": 27.9100, "min": 12},
            {"name": "Автогара", "lat": 43.2183, "lon": 27.8966, "min": 19}
        ]
    }
}

SPEEDS = {"🐢 Лежерно (3.6 км/ч)": 1.0, "🚶 Нормално (5.0 км/ч)": 1.4, "🏃 Тичане (8.0 км/ч)": 2.2}

def calculate_straight_distance(lat1, lon1, lat2, lon2):
    R = 6371000
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    a = math.sin(math.radians(lat2 - lat1)/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(math.radians(lon2 - lon1)/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))

def get_walking_route(lat1, lon1, lat2, lon2):
    try:
        url = f"http://router.project-osrm.org/route/v1/foot/{lon1},{lat1};{lon2},{lat2}?overview=full&geometries=geojson"
        response = requests.get(url).json()
        if response.get("code") == "Ok":
            return response["routes"][0]["distance"], [[c[1], c[0]] for c in response["routes"][0]["geometry"]["coordinates"]]
    except:
        pass
    return calculate_straight_distance(lat1, lon1, lat2, lon2), [[lat1, lon1], [lat2, lon2]]

def get_bus_position(stops, current_min):
    """Смята позицията на конкретен автобус спрямо неговото разписание"""
    if current_min <= stops[0]["min"]: return stops[0]["lat"], stops[0]["lon"]
    if current_min >= stops[-1]["min"]: return stops[-1]["lat"], stops[-1]["lon"]
    for i in range(len(stops) - 1):
        s1, s2 = stops[i], stops[i+1]
        if s1["min"] <= current_min <= s2["min"]:
            t = (current_min - s1["min"]) / (s2["min"] - s1["min"])
            return s1["lat"] + t * (s2["lat"] - s1["lat"]), s1["lon"] + t * (s2["lon"] - s1["lon"])
    return stops[0]["lat"], stops[0]["lon"]

def get_nearest_stop_for_line(u_lat, u_lon, line_id):
    closest_stop = None
    min_distance = float('inf')
    for stop in ROUTES[line_id]["stops"]:
        dist = calculate_straight_distance(u_lat, u_lon, stop["lat"], stop["lon"])
        if dist < min_distance:
            min_distance = dist
            closest_stop = stop
    return closest_stop

# --- ИНТЕРФЕЙС ---
st.set_page_config(page_title="Varna Traffic Control", layout="wide")
st.title("🚌 Варна: Мулти-линии и Live движение")

with st.sidebar:
    st.header("⚙️ Контролно табло")
    
    # Live режимът!
    live_mode = st.toggle("🔴 LIVE РЕЖИМ (Автоматично движение)")
    if not live_mode:
        st.session_state.current_time = st.slider("Ръчно време (мин)", 0.0, 20.0, st.session_state.current_time)
    else:
        st.info("Времето тече автоматично! Картата ще мига при презареждане.")
        
    selected_line = st.selectbox("Коя линия гониш?", list(ROUTES.keys()))
    user_speed_label = st.selectbox("Твоето темпо:", list(SPEEDS.keys()))
    user_speed = SPEEDS[user_speed_label]

# Логика за гонената линия
target_stop = get_nearest_stop_for_line(st.session_state.user_lat, st.session_state.user_lon, selected_line)
dist_to_stop, walking_path = get_walking_route(st.session_state.user_lat, st.session_state.user_lon, target_stop["lat"], target_stop["lon"])
time_to_stop = (target_stop["min"] - st.session_state.current_time) * 60

col1, col2 = st.columns([1, 2])

with col1:
    st.subheader(f"Цел: Линия {selected_line} (Спирка {target_stop['name']})")
    st.metric("Пешеходен път", f"{dist_to_stop:.0f} м")
    
    if time_to_stop < 0:
        st.error("💀 Този рейс вече мина!")
    else:
        st.metric("Автобусът идва след", f"{time_to_stop/60:.1f} мин")
        req_speed = dist_to_stop / time_to_stop if time_to_stop > 0 else 999
        if req_speed <= user_speed: st.success("✅ Спокойно, успяваш.")
        else: st.warning(f"🏃 БЪРЗАЙ! Нужна скорост: {req_speed*3.6:.1f} км/ч")

with col2:
    m = folium.Map(location=[43.2100, 27.9200], zoom_start=14)
    
    # 🌟 Чертаем всички линии и техните автобуси
    for line_id, line_data in ROUTES.items():
        color = line_data["color"]
        stops = line_data["stops"]
        
        # Маршрут
        folium.PolyLine([[s["lat"], s["lon"]] for s in stops], color=color, weight=3, opacity=0.3).add_to(m)
        # Спирки
        for s in stops:
            folium.CircleMarker([s["lat"], s["lon"]], radius=4, color=color, fill=True, popup=f"Спирка {s['name']} ({line_id})").add_to(m)
        
        # Самият Автобус!
        bus_lat, bus_lon = get_bus_position(stops, st.session_state.current_time)
        folium.Marker([bus_lat, bus_lon], icon=folium.Icon(color=color, icon="bus", prefix="fa"), popup=f"Рейс {line_id}").add_to(m)
    
    # Чертаем твоя пешеходен маршрут до избраната линия
    folium.PolyLine(walking_path, color="orange", weight=4, opacity=0.8).add_to(m)
    folium.Marker([st.session_state.user_lat, st.session_state.user_lon], icon=folium.Icon(color="green", icon="user")).add_to(m)
    
    map_data = st_folium(m, width=800, height=500, returned_objects=["last_clicked"])

# Логика за кликане
if map_data and map_data.get("last_clicked"):
    clicked_lat = map_data["last_clicked"]["lat"]
    clicked_lon = map_data["last_clicked"]["lng"]
    if clicked_lat != st.session_state.user_lat or clicked_lon != st.session_state.user_lon:
        st.session_state.user_lat, st.session_state.user_lon = clicked_lat, clicked_lon
        st.rerun()

# 🔴 ЛОГИКАТА ЗА АВТОМАТИЧНОТО ДВИЖЕНИЕ
if live_mode:
    # Забързваме времето: добавяме 0.2 минути (12 секунди в реалния свят) при всяко завъртане
    st.session_state.current_time += 0.2 
    if st.session_state.current_time > 20.0:
        st.session_state.current_time = 0.0 # Връщаме рейсовете в началото
    
    time.sleep(1.5) # Изчакваме 1.5 секунди преди да презаредим
    st.rerun()