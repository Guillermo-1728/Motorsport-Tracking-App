import json
import requests
from datetime import datetime, timedelta, timezone
from icalendar import Calendar
from dateutil import parser
import re

# Configuración de categorías y fuentes
SOURCES = {
    "F1": "https://api.jolpi.ca/ergast/f1/current.json",
    "F2": "https://api.jolpi.ca/ergast/f2/current.json",
    "F3": "https://api.jolpi.ca/ergast/f3/current.json",
    "MotoGP": "https://www.toomuchracing.com/calendar/moto-gp.ics",
    "WEC": "https://www.toomuchracing.com/calendar/wec.ics",
    "IndyCar": "https://www.toomuchracing.com/calendar/indycar.ics",
    "Formula E": "https://www.toomuchracing.com/calendar/formula-e.ics",
    "NASCAR": "https://www.toomuchracing.com/calendar/nascar.ics",
    "IMSA": "https://www.toomuchracing.com/calendar/imsa.ics",
    "GTWC": "https://www.toomuchracing.com/calendar/gtwc.ics",
    "GTWCE": "https://www.toomuchracing.com/calendar/gtwce.ics",
    "ELMS": "https://www.toomuchracing.com/calendar/elms.ics",
    "Supercars": "https://www.toomuchracing.com/calendar/supercars.ics"
}

def fetch_jolpica_data(category, url):
    events = []
    try:
        res = requests.get(url, timeout=15).json()
        races = res["MRData"]["RaceTable"]["Races"]
        for r in races:
            sessions = []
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
                    sessions.append({"id": f"{category.lower()}_{r['round']}_{key}", "name": label, "startUtc": dt_str})
            
            race_dt = f"{r['date']}T{r.get('time', '14:00:00Z')}"
            sessions.append({"id": f"{category.lower()}_{r['round']}_race", "name": "Carrera", "startUtc": race_dt})
            
            events.append({
                "id": f"{category.lower()}_{r['round']}",
                "category": category,
                "title": r["raceName"],
                "circuit": r["Circuit"]["circuitName"],
                "sessions": sorted(sessions, key=lambda x: x["startUtc"])
            })
    except Exception as e:
        print(f"Error en {category} (Jolpica): {e}")
    return events

def fetch_ics_data(category, url):
    events_map = {}
    try:
        res = requests.get(url, timeout=15)
        cal = Calendar.from_ical(res.content)
        
        for component in cal.walk():
            if component.name == "VEVENT":
                summary = component.get('summary')
                description = component.get('description', '')
                location = component.get('location', 'Circuito desconocido')
                dt_start = component.get('dtstart').dt
                
                if not isinstance(dt_start, datetime):
                    dt_start = datetime.combine(dt_start, datetime.min.time()).replace(tzinfo=timezone.utc)
                
                if dt_start.tzinfo is None:
                    dt_start = dt_start.replace(tzinfo=timezone.utc)
                
                # Normalizar a UTC
                dt_start_utc = dt_start.astimezone(timezone.utc)
                dt_iso = dt_start_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

                # Agrupar por título (evento principal)
                # Intentamos extraer el nombre del GP del summary
                # Muchos ICS de toomuchracing tienen formato: "F1: Spanish Grand Prix - FP1"
                title = summary
                session_name = "Evento"
                
                if ":" in summary:
                    parts = summary.split(":", 1)
                    title = parts[1].strip()
                
                # Detectar sesión
                session_keywords = {
                    "Practice": "Libres",
                    "FP1": "Libres 1",
                    "FP2": "Libres 2",
                    "FP3": "Libres 3",
                    "Qualifying": "Clasificación",
                    "Qualy": "Clasificación",
                    "Sprint": "Sprint",
                    "Race": "Carrera",
                    "Main Race": "Carrera"
                }
                
                for kw, label in session_keywords.items():
                    if kw.lower() in summary.lower():
                        session_name = label
                        title = title.replace(kw, "").strip(" -")
                        break
                
                event_key = f"{category}_{title}_{location}"
                if event_key not in events_map:
                    events_map[event_key] = {
                        "id": f"{category.lower()}_{hash(event_key) & 0xffffffff}",
                        "category": category,
                        "title": title,
                        "circuit": location,
                        "sessions": []
                    }
                
                events_map[event_key]["sessions"].append({
                    "id": f"{category.lower()}_s_{hash(summary + dt_iso) & 0xffffffff}",
                    "name": session_name,
                    "startUtc": dt_iso
                })

        for event in events_map.values():
            event["sessions"].sort(key=lambda x: x["startUtc"])
            
    except Exception as e:
        print(f"Error en {category} (ICS): {e}")
    
    return list(events_map.values())

def fetch_standings_f1():
    standings = []
    try:
        res = requests.get("https://api.jolpi.ca/ergast/f1/current/driverStandings.json", timeout=15).json()
        lists = res["MRData"]["StandingsTable"]["StandingsLists"]
        if lists:
            for d in lists[0]["DriverStandings"]:
                standings.append({
                    "position": int(d["position"]),
                    "driver": f"{d['Driver']['givenName']} {d['Driver']['familyName']}",
                    "team": d["Constructors"][0]["name"] if d["Constructors"] else "-",
                    "points": float(d["points"])
                })
    except Exception as e:
        print("Error en Standings F1:", e)
    return standings

def main():
    all_events = []
    
    for category, url in SOURCES.items():
        print(f"Procesando {category}...")
        if "jolpi.ca" in url:
            all_events.extend(fetch_jolpica_data(category, url))
        else:
            all_events.extend(fetch_ics_data(category, url))
    
    # Filtrado: ayer a +21 días
    now = datetime.now(timezone.utc)
    start_filter = now - timedelta(days=1)
    end_filter = now + timedelta(days=21)
    
    filtered_events = []
    for event in all_events:
        # Un evento es válido si ALGUNA de sus sesiones está en el rango
        valid_sessions = []
        for s in event["sessions"]:
            s_dt = parser.isoparse(s["startUtc"])
            if start_filter <= s_dt <= end_filter:
                valid_sessions.append(s)
        
        if valid_sessions:
            # Mantener todas las sesiones del evento si al menos una entra en rango? 
            # O solo las de rango? El usuario pide "guardar únicamente los comprendidos entre ayer y próximos 21 días"
            # Generalmente se prefiere ver el GP completo si está cerca.
            # Pero siguiendo instrucción literal:
            event["sessions"] = valid_sessions
            filtered_events.append(event)

    # Ordenar por la fecha de la primera sesión
    filtered_events.sort(key=lambda x: x["sessions"][0]["startUtc"] if x["sessions"] else "9999")

    # Standings (solo F1 por ahora como base real, otros pueden ser placeholders o vacíos)
    standings_data = {
        "F1": fetch_standings_f1()
    }
    # Añadir llaves vacías para el resto para evitar nulos en Android si se requiere
    for cat in SOURCES.keys():
        if cat not in standings_data:
            standings_data[cat] = []

    output = {
        "updatedAt": now.isoformat(),
        "events": filtered_events,
        "standings": standings_data
    }

    with open("datos.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    
    print(f"Proceso finalizado. {len(filtered_events)} eventos guardados.")

if __name__ == "__main__":
    main()
