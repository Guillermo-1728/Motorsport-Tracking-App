import json
import re
import requests
from datetime import datetime, timezone
from dateutil import parser as date_parser
from icalendar import Calendar

NOW_UTC = datetime.now(timezone.utc)
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MotorsportTrackingApp/1.0"
}

# 1. Categorías ya verificadas en sportstimes/f1 (JSON uniforme)
SPORTSTIMES_SOURCES = {
    "F1": "f1",
    "F2": "f2",
    "F3": "f3",
    "MotoGP": "motogp",
    "IndyCar": "indycar",
    "Formula E": "fe",
}

# 2. Categorías de resistencia, GT y turismos vía feeds .ics públicos en GitHub / oficiales
# (Usan el estándar iCalendar VEVENT con fechas UTC)
ICS_SOURCES = {
    "WEC": [
        "https://raw.githubusercontent.com/sportstimes/wec/main/_db/wec/2026.ics",
        "https://ics.ecal.com/ecal-sub/65e0b8c9e5b8d90008b8a1b2/FIA%20WEC.ics",
    ],
    "IMSA": [
        "https://ics.ecal.com/ecal-sub/65e0b91de5b8d90008b8a1b5/IMSA.ics",
    ],
    "GTWC": [
        "https://ics.ecal.com/ecal-sub/65e0b960e5b8d90008b8a1b8/GT%20World%20Challenge%20America.ics",
    ],
    "GTWCE": [
        "https://ics.ecal.com/ecal-sub/65e0b98ee5b8d90008b8a1bb/GT%20World%20Challenge%20Europe.ics",
    ],
    "ELMS": [
        "https://ics.ecal.com/ecal-sub/65e0b9b8e5b8d90008b8a1be/European%20Le%20Mans%20Series.ics",
    ],
    "Supercars": [
        "https://ics.ecal.com/ecal-sub/65e0b9e2e5b8d90008b8a1c1/Repco%20Supercars%20Championship.ics",
    ],
}

SESSION_LABELS = {
    "fp1": "Libres 1",
    "fp2": "Libres 2",
    "fp3": "Libres 3",
    "practice": "Entrenamientos Libres",
    "qualifying": "Clasificación",
    "quali": "Clasificación",
    "hyperpole": "Hyperpole",
    "sprintQualifying": "Clasificación Sprint",
    "sprintShootout": "Clasificación Sprint",
    "sprint": "Carrera Sprint",
    "race": "Carrera",
    "race1": "Carrera 1",
    "race2": "Carrera 2",
    "race3": "Carrera 3",
    "feature": "Carrera Principal",
}


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def to_utc_iso(dt_val) -> str | None:
    if not dt_val:
        return None
    try:
        if isinstance(dt_val, str):
            dt = date_parser.parse(dt_val)
        elif isinstance(dt_val, datetime):
            dt = dt_val
        else:
            dt = datetime(dt_val.year, dt_val.month, dt_val.day, 14, 0, tzinfo=timezone.utc)

        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return None


def translate_session_name(raw_name: str) -> str:
    name_low = raw_name.lower()
    if "sprint" in name_low and ("qual" in name_low or "shootout" in name_low):
        return "Clasificación Sprint"
    if "sprint" in name_low:
        return "Carrera Sprint"
    if "hyperpole" in name_low:
        return "Hyperpole"
    if "qual" in name_low or "q1" in name_low or "q2" in name_low:
        return "Clasificación"
    if "practice 1" in name_low or "fp1" in name_low:
        return "Libres 1"
    if "practice 2" in name_low or "fp2" in name_low:
        return "Libres 2"
    if "practice 3" in name_low or "fp3" in name_low:
        return "Libres 3"
    if "practice" in name_low:
        return "Entrenamientos Libres"
    if "race" in name_low or "main" in name_low:
        return "Carrera"
    return raw_name.strip()


def fetch_f1_standings() -> list:
    standings = []
    try:
        resp = requests.get(
            "https://api.jolpi.ca/ergast/f1/current/driverStandings.json",
            headers=HEADERS,
            timeout=15,
        )
        if resp.status_code != 200 or not resp.text.strip():
            print(f"[AVISO] Clasificación F1 vacía (HTTP {resp.status_code}).")
            return []
        data = resp.json()
        lists = data.get("MRData", {}).get("StandingsTable", {}).get("StandingsLists", [])
        if lists:
            for d in lists[0]["DriverStandings"]:
                standings.append({
                    "position": int(d["position"]),
                    "driver": f"{d['Driver']['givenName']} {d['Driver']['familyName']}",
                    "team": d["Constructors"][0]["name"] if d["Constructors"] else "-",
                    "points": float(d["points"]),
                })
        print(f"[OK] Clasificación F1: {len(standings)} pilotos.")
    except Exception as e:
        print(f"[AVISO] Clasificación F1 omitida: {e}")
    return standings


def fetch_category_from_sportstimes(category: str, slug: str, year: int) -> list:
    url = f"https://raw.githubusercontent.com/sportstimes/f1/main/_db/{slug}/{year}.json"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        if resp.status_code != 200:
            print(f"[AVISO] {category}: HTTP {resp.status_code} ({url})")
            return []

        data = resp.json()
        races = data.get("races", [])
        events = []

        for idx, r in enumerate(races):
            title = r.get("name") or f"{category} Ronda {idx + 1}"
            circuit = r.get("location") or r.get("circuit") or "Circuito oficial"
            raw_sessions = r.get("sessions", {})

            sessions = []
            if isinstance(raw_sessions, dict):
                for s_key, s_val in raw_sessions.items():
                    iso_dt = to_utc_iso(s_val)
                    if iso_dt:
                        label = SESSION_LABELS.get(s_key, s_key.capitalize())
                        sessions.append({
                            "id": f"{slug}_{year}_{idx}_{s_key}",
                            "name": label,
                            "startUtc": iso_dt,
                        })

            if sessions:
                sessions.sort(key=lambda x: x["startUtc"])
                events.append({
                    "id": f"{slug}_{year}_{idx}_{slugify(title)}",
                    "category": category,
                    "title": title,
                    "circuit": circuit,
                    "sessions": sessions,
                })

        print(f"[OK] {category}: {len(events)} eventos descargados.")
        return events
    except Exception as e:
        print(f"[ERROR] {category}: {e}")
        return []


def fetch_nascar(year: int) -> list:
    """Descarga el calendario oficial de NASCAR Cup Series desde su feed JSON público."""
    url = f"https://cf.nascar.com/cacher/{year}/race_list_basic.json"
    events = []
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        if resp.status_code != 200:
            print(f"[AVISO] NASCAR: HTTP {resp.status_code} ({url})")
            return []

        data = resp.json()
        # series_1 corresponde a NASCAR Cup Series
        races = data.get("series_1", []) if isinstance(data, dict) else []
        for idx, r in enumerate(races):
            title = r.get("race_name") or f"NASCAR Ronda {idx + 1}"
            circuit = r.get("track_name") or "Óvalo NASCAR"
            raw_dt = r.get("date_scheduled") or r.get("race_date")
            iso_dt = to_utc_iso(raw_dt)
            if not iso_dt:
                continue

            sessions = []
            if r.get("qualifying_date"):
                q_iso = to_utc_iso(r["qualifying_date"])
                if q_iso:
                    sessions.append({
                        "id": f"nascar_{year}_{idx}_qualy",
                        "name": "Clasificación",
                        "startUtc": q_iso,
                    })

            sessions.append({
                "id": f"nascar_{year}_{idx}_race",
                "name": "Carrera",
                "startUtc": iso_dt,
            })
            sessions.sort(key=lambda x: x["startUtc"])

            events.append({
                "id": f"nascar_{year}_{idx}_{slugify(title)}",
                "category": "NASCAR",
                "title": title,
                "circuit": circuit,
                "sessions": sessions,
            })

        print(f"[OK] NASCAR: {len(events)} eventos descargados.")
        return events
    except Exception as e:
        print(f"[ERROR] NASCAR: {e}")
        return []


def fetch_ics_category(category: str, urls: list[str], year: int) -> list:
    """Intenta descargar el calendario .ics desde una lista de espejos oficiales."""
    for url in urls:
        try:
            resp = requests.get(url, headers=HEADERS, timeout=15)
            if resp.status_code != 200 or b"BEGIN:VCALENDAR" not in resp.content:
                continue

            cal = Calendar.from_ical(resp.content)
            grouped_events = {}

            for idx, component in enumerate(cal.walk()):
                if component.name != "VEVENT":
                    continue

                dtstart = component.get("dtstart")
                if not dtstart:
                    continue

                iso_dt = to_utc_iso(dtstart.dt)
                if not iso_dt or not iso_dt.startswith(str(year)):
                    continue

                summary = str(component.get("summary", "Carrera")).strip()
                location = str(component.get("location", "")).strip() or "Circuito oficial"

                clean_summary = re.sub(rf"^{re.escape(category)}\s*[:\-]\s*", "", summary, flags=re.IGNORECASE)
                if " - " in clean_summary:
                    parts = clean_summary.rsplit(" - ", 1)
                    event_title = parts[0].strip()
                    session_label = translate_session_name(parts[1].strip())
                else:
                    event_title = clean_summary
                    session_label = "Carrera"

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

            if result:
                print(f"[OK] {category} (.ics): {len(result)} eventos descargados.")
                return result
        except Exception:
            continue

    print(f"[AVISO] {category}: Ningún feed .ics respondió con eventos de {year}.")
    return []


def main():
    current_year = NOW_UTC.year
    all_events = []

    # 1. Monoplazas y MotoGP (sportstimes/f1)
    for category, slug in SPORTSTIMES_SOURCES.items():
        all_events.extend(fetch_category_from_sportstimes(category, slug, current_year))

    # 2. NASCAR (Feed oficial JSON)
    all_events.extend(fetch_nascar(current_year))

    # 3. Resistencia, GT y Turismos (.ics)
    for category, urls in ICS_SOURCES.items():
        all_events.extend(fetch_ics_category(category, urls, current_year))

    # Ordenar todos los eventos cronológicamente
    all_events.sort(key=lambda ev: ev["sessions"][0]["startUtc"] if ev["sessions"] else "9999-12-31T23:59:59Z")

    output = {
        "updatedAt": NOW_UTC.isoformat(),
        "events": all_events,
        "standings": {
            "F1": fetch_f1_standings(),
            "MotoGP": [],
            "WEC": [],
        },
    }

    with open("datos.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"\nGuardado datos.json con un total de {len(all_events)} eventos.")


if __name__ == "__main__":
    main()