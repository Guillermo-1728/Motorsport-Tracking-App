import json
import re
import requests
from datetime import datetime, timezone, timedelta
from dateutil import parser as date_parser
from icalendar import Calendar

# Ventana de fechas: desde hace 2 días hasta los próximos 28 días
NOW_UTC = datetime.now(timezone.utc)
MIN_DATE = NOW_UTC - timedelta(days=2)
MAX_DATE = NOW_UTC + timedelta(days=28)

HEADERS = {
    "User-Agent": "MotorsportTrackingApp/1.0 (+https://github.com/Guillermo-1728/Motorsport-Tracking-App)"
}

# Feeds JSON públicos de moto-db (vishwapramuditha/moto-db)
MOTO_DB_SOURCES = {
    "MotoGP": "https://raw.githubusercontent.com/vishwapramuditha/moto-db/main/motogp/schedule.json",
    "WEC": "https://raw.githubusercontent.com/vishwapramuditha/moto-db/main/wec/schedule.json",
    "IndyCar": "https://raw.githubusercontent.com/vishwapramuditha/moto-db/main/indycar/schedule.json",
    "Formula E": "https://raw.githubusercontent.com/vishwapramuditha/moto-db/main/formula-e/schedule.json",
    "NASCAR": "https://raw.githubusercontent.com/vishwapramuditha/moto-db/main/nascar/schedule.json",
    "F2": "https://raw.githubusercontent.com/vishwapramuditha/moto-db/main/f2/schedule.json",
    "F3": "https://raw.githubusercontent.com/vishwapramuditha/moto-db/main/f3/schedule.json",
}

# Feeds .ics (iCal) públicos estables (toomuchracing / motorsport calendars)
ICS_SOURCES = {
    "IMSA": "https://toomuchracing.com/calendar/imsa.ics",
    "GTWC": "https://toomuchracing.com/calendar/gtwca.ics",
    "GTWCE": "https://toomuchracing.com/calendar/gtwce.ics",
    "ELMS": "https://toomuchracing.com/calendar/elms.ics",
    "Supercars": "https://toomuchracing.com/calendar/supercars.ics",
}


def to_utc_iso(dt_val) -> str | None:
    """Convierte cualquier string o objeto datetime a ISO-8601 UTC terminado en Z."""
    if not dt_val:
        return None
    if isinstance(dt_val, str):
        dt = date_parser.parse(dt_val)
    elif isinstance(dt_val, datetime):
        dt = dt_val
    else:
        # Si es solo una fecha (date sin hora), asumimos mediodía UTC
        dt = datetime(dt_val.year, dt_val.month, dt_val.day, 12, 0, tzinfo=timezone.utc)

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)

    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def is_in_window(iso_utc: str) -> bool:
    """Comprueba si la sesión entra en la ventana temporal activa."""
    dt = date_parser.parse(iso_utc)
    return MIN_DATE <= dt <= MAX_DATE


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def translate_session_name(raw_name: str) -> str:
    """Normaliza los nombres habituales de sesiones al español."""
    name_low = raw_name.lower()
    if "sprint" in name_low and ("qual" in name_low or "shootout" in name_low):
        return "Clasificación Sprint"
    if "sprint" in name_low:
        return "Carrera Sprint"
    if "hyperpole" in name_low:
        return "Hyperpole"
    if "qual" in name_low or "q1" in name_low or "q2" in name_low:
        return "Clasificación"
    if "warmup" in name_low or "warm up" in name_low:
        return "Warm Up"
    if "fp1" in name_low or "practice 1" in name_low or "free practice 1" in name_low:
        return "Libres 1"
    if "fp2" in name_low or "practice 2" in name_low or "free practice 2" in name_low:
        return "Libres 2"
    if "fp3" in name_low or "practice 3" in name_low or "free practice 3" in name_low:
        return "Libres 3"
    if "practice" in name_low:
        return "Entrenamientos Libres"
    if "race" in name_low or "main" in name_low or "feature" in name_low:
        return "Carrera"
    return raw_name.strip()


def fetch_f1_data():
    """Descarga calendario completo y clasificación de pilotos de F1 (Jolpica API)."""
    events = []
    standings = []

    try:
        res = requests.get("https://api.jolpi.ca/ergast/f1/current.json", headers=HEADERS, timeout=15).json()
        races = res["MRData"]["RaceTable"]["Races"]
        for r in races:
            sessions = []
            session_map = [
                ("FirstPractice", "Libres 1"),
                ("SecondPractice", "Libres 2"),
                ("ThirdPractice", "Libres 3"),
                ("SprintQualifying", "Clasificación Sprint"),
                ("Sprint", "Carrera Sprint"),
                ("Qualifying", "Clasificación"),
            ]
            for key, label in session_map:
                if key in r:
                    dt_str = f"{r[key]['date']}T{r[key]['time']}"
                    sessions.append({"id": f"f1_{r['round']}_{key}", "name": label, "startUtc": dt_str})

            race_dt = f"{r['date']}T{r.get('time', '14:00:00Z')}"
            sessions.append({"id": f"f1_{r['round']}_race", "name": "Carrera", "startUtc": race_dt})

            events.append({
                "id": f"f1_{r['round']}",
                "category": "F1",
                "title": r["raceName"],
                "circuit": r["Circuit"]["circuitName"],
                "sessions": sessions,
            })
        print(f"[OK] F1: {len(events)} eventos cargados.")
    except Exception as e:
        print(f"[ERROR] Calendario F1: {e}")

    try:
        res_st = requests.get("https://api.jolpi.ca/ergast/f1/current/driverStandings.json", headers=HEADERS, timeout=15).json()
        lists = res_st["MRData"]["StandingsTable"]["StandingsLists"]
        if lists:
            for d in lists[0]["DriverStandings"]:
                standings.append({
                    "position": int(d["position"]),
                    "driver": f"{d['Driver']['givenName']} {d['Driver']['familyName']}",
                    "team": d["Constructors"][0]["name"] if d["Constructors"] else "-",
                    "points": float(d["points"]),
                })
    except Exception as e:
        print(f"[ERROR] Clasificación F1: {e}")

    return events, standings


def fetch_motodb_category(category: str, url: str) -> list:
    """Descarga y agrupa sesiones desde los JSON de moto-db."""
    grouped_events = {}
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        if resp.status_code != 200:
            print(f"[AVISO] {category}: HTTP {resp.status_code} en {url}")
            return []

        data = resp.json()
        # moto-db puede devolver una lista directa de sesiones o un dict con clave 'events'/'races'
        items = data if isinstance(data, list) else data.get("events", data.get("races", []))

        for idx, item in enumerate(items):
            title = item.get("grand_prix") or item.get("event") or item.get("title") or item.get("name") or f"{category} Event"
            circuit = item.get("circuit") or item.get("location") or item.get("track") or "Circuito por confirmar"

            # Caso A: el item ya trae una lista de sesiones
            if "sessions" in item and isinstance(item["sessions"], list):
                event_sessions = []
                for s_idx, s in enumerate(item["sessions"]):
                    raw_dt = s.get("start") or s.get("date") or s.get("datetime") or s.get("startUtc")
                    iso_dt = to_utc_iso(raw_dt)
                    if iso_dt and is_in_window(iso_dt):
                        s_name = translate_session_name(s.get("name") or s.get("session") or "Sesión")
                        event_sessions.append({
                            "id": f"{slugify(category)}_{slugify(title)}_{s_idx}",
                            "name": s_name,
                            "startUtc": iso_dt,
                        })
                if event_sessions:
                    ev_key = slugify(title)
                    grouped_events[ev_key] = {
                        "id": f"{slugify(category)}_{ev_key}",
                        "category": category,
                        "title": title,
                        "circuit": circuit,
                        "sessions": sorted(event_sessions, key=lambda x: x["startUtc"]),
                    }
            else:
                # Caso B: cada elemento del JSON es una sesión individual
                raw_dt = item.get("start") or item.get("date") or item.get("datetime") or item.get("start_time")
                iso_dt = to_utc_iso(raw_dt)
                if not iso_dt or not is_in_window(iso_dt):
                    continue

                session_raw = item.get("session") or item.get("type") or item.get("name") or "Carrera"
                ev_key = slugify(title)
                if ev_key not in grouped_events:
                    grouped_events[ev_key] = {
                        "id": f"{slugify(category)}_{ev_key}",
                        "category": category,
                        "title": title,
                        "circuit": circuit,
                        "sessions": [],
                    }
                grouped_events[ev_key]["sessions"].append({
                    "id": f"{slugify(category)}_{ev_key}_{idx}",
                    "name": translate_session_name(session_raw),
                    "startUtc": iso_dt,
                })

        result = list(grouped_events.values())
        for ev in result:
            ev["sessions"].sort(key=lambda x: x["startUtc"])
        print(f"[OK] {category} (JSON): {len(result)} eventos activos.")
        return result
    except Exception as e:
        print(f"[ERROR] {category} (JSON): {e}")
        return []


def fetch_ics_category(category: str, url: str) -> list:
    """Descarga y parsea calendarios .ics (iCal) agrupando sesiones por fin de semana."""
    grouped_events = {}
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        if resp.status_code != 200:
            print(f"[AVISO] {category} (.ics): HTTP {resp.status_code} en {url}")
            return []

        cal = Calendar.from_ical(resp.content)
        for idx, component in enumerate(cal.walk()):
            if component.name != "VEVENT":
                continue

            dtstart = component.get("dtstart")
            if not dtstart:
                continue

            iso_dt = to_utc_iso(dtstart.dt)
            if not iso_dt or not is_in_window(iso_dt):
                continue

            summary = str(component.get("summary", "Carrera")).strip()
            location = str(component.get("location", "")).strip() or "Circuito oficial"

            # Limpiar prefijos típicos del summary (ej. "IMSA: Daytona - Race" -> title="Daytona", session="Carrera")
            clean_summary = re.sub(rf"^{re.escape(category)}\s*[:\-]\s*", "", summary, flags=re.IGNORECASE)
            if " - " in clean_summary:
                parts = clean_summary.rsplit(" - ", 1)
                event_title = parts[0].strip()
                session_label = translate_session_name(parts[1].strip())
            else:
                event_title = clean_summary
                session_label = translate_session_name(clean_summary)

            # Agrupar sesiones del mismo Gran Premio / semana
            dt_obj = date_parser.parse(iso_dt)
            year_week = f"{dt_obj.isocalendar().year}_w{dt_obj.isocalendar().week}"
            ev_key = f"{slugify(event_title)}_{year_week}"

            if ev_key not in grouped_events:
                grouped_events[ev_key] = {
                    "id": f"{slugify(category)}_{ev_key}",
                    "category": category,
                    "title": event_title,
                    "circuit": location,
                    "sessions": [],
                }

            grouped_events[ev_key]["sessions"].append({
                "id": f"{slugify(category)}_{ev_key}_{idx}",
                "name": session_label,
                "startUtc": iso_dt,
            })

        result = list(grouped_events.values())
        for ev in result:
            ev["sessions"].sort(key=lambda x: x["startUtc"])
        print(f"[OK] {category} (.ics): {len(result)} eventos activos.")
        return result
    except Exception as e:
        print(f"[ERROR] {category} (.ics): {e}")
        return []


def main():
    all_events = []

    # 1. F1 (Calendario completo + Clasificación)
    f1_events, f1_standings = fetch_f1_data()
    all_events.extend(f1_events)

    # 2. Categorías en moto-db (JSON)
    for category, url in MOTO_DB_SOURCES.items():
        all_events.extend(fetch_motodb_category(category, url))

    # 3. Categorías en calendarios .ics
    for category, url in ICS_SOURCES.items():
        all_events.extend(fetch_ics_category(category, url))

    # Ordenar todos los eventos cronológicamente según su primera sesión
    all_events.sort(key=lambda ev: ev["sessions"][0]["startUtc"] if ev["sessions"] else "9999-12-31T23:59:59Z")

    output = {
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "events": all_events,
        "standings": {
            "F1": f1_standings,
            "MotoGP": [],
            "WEC": [],
        },
    }

    with open("datos.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"\nGuardado datos.json con un total de {len(all_events)} eventos.")


if __name__ == "__main__":
    main()