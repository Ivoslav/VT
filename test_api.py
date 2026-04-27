import requests

def get_active_buses(line_id):
    active_buses = {}
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        'X-Requested-With': 'XMLHttpRequest',
        'Referer': f'https://varnatraffic.com/Line/Index/{line_id}'
    }

    print(f"📡 Търсим автобуси по линия {line_id}...")

    # Въртим цикъл за Посока 0 (Напред) и Посока 1 (Навръщане)
    for direction in [0, 1]:
        url = f"https://varnatraffic.com/Ajax/GetLineState?line={line_id}&direction={direction}"
        
        try:
            response = requests.get(url, headers=headers, timeout=5)
            if response.status_code == 200:
                data = response.json()
                
                # Минаваме през всяка спирка
                for station in data.get("stations", []):
                    time_info = station.get("time")
                    
                    # Ако на тази спирка има 'device' (автобус), го записваме!
                    if time_info and time_info.get("device"):
                        bus_id = time_info["device"]
                        active_buses[bus_id] = {
                            "station_name": station["text"],
                            "lat": station["position"]["lat"],
                            "lon": station["position"]["lon"],
                            "schedule": time_info.get("schedule"),
                            "direction": direction
                        }
            else:
                print(f"⚠️ Грешка {response.status_code} за посока {direction}")
                
        except Exception as e:
            print(f"❌ Грешка при връзката: {e}")

    return active_buses

if __name__ == "__main__":
    # Тестваме с 148
    buses = get_active_buses(148)
    
    print("\n✅ РЕЗУЛТАТИ:")
    if not buses:
        print("В момента няма нито един автобус на пътя.")
    else:
        for bus_id, info in buses.items():
            dir_text = "Посока 0" if info['direction'] == 0 else "Посока 1"
            print(f"🚌 Рейс [{bus_id}] е на спирка '{info['station_name']}' | {dir_text} | Очаква се в: {info['schedule']}")