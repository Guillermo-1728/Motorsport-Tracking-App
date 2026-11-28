import json
import requests
from datetime import datetime, timezone

def fetch_f1_data():
    events = []
    standings = []
    
    # 1. Calendario actual de F1 (Jolpica API)
    try:
        res = requests.get("https://api.jolpi.ca/ergast/f1/current.json", timeout=15).json()
        races = res["MRData"]["RaceTable"]["Races"]
        for r in races:
            sessions = []
            # Sesiones habituales si existen en la API
            session_map = [
                ("FirstPractice", "Libres 1"),
                ("SecondPractice", "Libres 2"),
                ("ThirdPractice", "Libres 3"),
                ("SprintQualifying", "Clasificación Sprint"),
                ("Sprint", "Carrera Sprint"),
                ("Qualifying", "Clasificación")
            ]
            for key, label in session_map:
                if key in r:
                    dt_str = f"{r[key]['date']}T{r[key]['time']}"
                    sessions.append({"id": f"f1_{r['round']}_{key}", "name": label, "startUtc": dt_str})
            
            # Carrera principal
            race_dt = f"{r['date']}T{r.get('time', '14:00:00Z')}"
            sessions.append({"id": f"f1_{r['round']}_race", "name": "Carrera", "startUtc": race_dt})
            
            events.append({
                "id": f"f1_{r['round']}",
                "category": "F1",
                "title": r["raceName"],
                "circuit": r["Circuit"]["circuitName"],
                "sessions": sessions
            })
    except Exception as e:
        print("Error descargando calendario F1:", e)

    # 2. Clasificación de pilotos F1
    try:
        res_st = requests.get("https://api.jolpi.ca/ergast/f1/current/driverStandings.json", timeout=15).json()
        lists = res_st["MRData"]["StandingsTable"]["StandingsLists"]
        if lists:
            for d in lists[0]["DriverStandings"]:
                standings.append({
                    "position": int(d["position"]),
                    "driver": f"{d['Driver']['givenName']} {d['Driver']['familyName']}",
                    "team": d["Constructors"][0]["name"] if d["Constructors"] else "-",
                    "points": float(d["points"])
                })
    except Exception as e:
        print("Error descargando clasificación F1:", e)

    return events, standings

def main():
    f1_events, f1_standings = fetch_f1_data()
    
    # Ejemplo base para MotoGP y WEC (luego puedes conectar sus fuentes .ics o scrapers aquí)
    extra_events = [
        {
            "id": "motogp_sample",
            "category": "MotoGP",
            "title": "GP de España - Jerez",
            "circuit": "Circuito de Jerez - Ángel Nieto",
            "sessions": [
                {"id": "mgp_1_qualy", "name": "Clasificación", "startUtc": "2026-11-28T09:50:00Z"},
                {"id": "mgp_1_sprint", "name": "Carrera Sprint", "startUtc": "2026-11-28T14:00:00Z"},
                {"id": "mgp_1_race", "name": "Carrera", "startUtc": "2026-11-29T13:00:00Z"}
            ]
        },
        {
            "id": "wec_sample",
            "category": "WEC",
            "title": "8 Horas de Baréin",
            "circuit": "Bahrain International Circuit",
            "sessions": [
                {"id": "wec_1_qualy", "name": "Hyperpole", "startUtc": "2026-11-28T13:00:00Z"},
                {"id": "wec_1_race", "name": "Carrera (8h)", "startUtc": "2026-11-29T11:00:00Z"}
            ]
        }
    ]

    output = {
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "events": f1_events + extra_events,
        "standings": {
            "F1": f1_standings,
            "MotoGP": [
                {"position": 1, "driver": "Jorge Martín", "team": "Aprilia Racing", "points": 312.0},
                {"position": 2, "driver": "Francesco Bagnaia", "team": "Ducati Lenovo", "points": 298.0},
                {"position": 3, "driver": "Marc Márquez", "team": "Ducati Lenovo", "points": 285.0}
            ],
            "WEC": [
                {"position": 1, "driver": "Estre / Lotterer / Vanthoor", "team": "Porsche Penske #6", "points": 152.0},
                {"position": 2, "driver": "Fuoco / Molina / Nielsen", "team": "Ferrari AF Corse #50", "points": 134.0}
            ]
        }
    }

    with open("datos.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
