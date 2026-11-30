import json
import os
import re
import requests
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from dateutil import parser as date_parser

NOW_UTC = datetime.now(timezone.utc)
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MotorsportTrackingApp/1.0",
    "Accept": "application/json",
}

SPORTSTIMES_SOURCES = {
    "F1": "f1",
    "F2": "f2",
    "F3": "f3",
    "MotoGP": "motogp",
    "IndyCar": "indycar",
    "Formula E": "fe",
}

SESSION_LABELS = {
    "fp1": "Libres 1",
    "fp2": "Libres 2",
    "fp3": "Libres 3",
    "practice": "Entrenamientos Libres",
    "warmup": "Warm Up",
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


def to_utc_iso(dt_val, default_tz=timezone.utc) -> str | None:
    if not dt_val:
        return None
    try:
        if isinstance(dt_val, str):
            dt = date_parser.parse(dt_val)
        elif isinstance(dt_val, datetime):
            dt = dt_val
        else:
            dt = datetime(dt_val.year, dt_val.month, dt_val.day, 14, 0, tzinfo=default_tz)

        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=default_tz)

        dt_utc = dt.astimezone(timezone.utc)
        return dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return None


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
    url = f"https://cf.nascar.com/cacher/{year}/race_list_basic.json"
    nascar_tz = ZoneInfo("America/New_York")
    events = []
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        if resp.status_code != 200:
            print(f"[AVISO] NASCAR: HTTP {resp.status_code} ({url})")
            return []

        data = resp.json()
        races = data.get("series_1", []) if isinstance(data, dict) else []
        for idx, r in enumerate(races):
            title = r.get("race_name") or f"NASCAR Ronda {idx + 1}"
            circuit = r.get("track_name") or "Óvalo NASCAR"
            raw_dt = r.get("date_scheduled") or r.get("race_date")
            iso_dt = to_utc_iso(raw_dt, default_tz=nascar_tz)
            if not iso_dt:
                continue

            sessions = []
            if r.get("qualifying_date"):
                q_iso = to_utc_iso(r["qualifying_date"], default_tz=nascar_tz)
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


def load_static_calendars() -> list:
    """Carga los calendarios locales de resistencia, GT y turismos desde scripts/static_calendars.json."""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    static_path = os.path.join(script_dir, "static_calendars.json")

    if not os.path.exists(static_path):
        print(f"[AVISO] No se encontró {static_path}.")
        return []

    try:
        with open(static_path, "r", encoding="utf-8") as f:
            events = json.load(f)

        counts = {}
        for ev in events:
            ev.get("sessions", []).sort(key=lambda x: x["startUtc"])
            cat = ev.get("category", "Otros")
            counts[cat] = counts.get(cat, 0) + 1

        for cat, total in counts.items():
            print(f"[OK] {cat} (local): {total} eventos cargados.")

        return events
    except Exception as e:
        print(f"[ERROR] Error leyendo static_calendars.json: {e}")
        return []


def main():
    current_year = NOW_UTC.year
    all_events = []

    # 1. Monoplazas y MotoGP (sportstimes/f1)
    for category, slug in SPORTSTIMES_SOURCES.items():
        all_events.extend(fetch_category_from_sportstimes(category, slug, current_year))

    # 2. NASCAR (Feed oficial JSON con conversión ET -> UTC)
    all_events.extend(fetch_nascar(current_year))

    # 3. Resistencia, GT y Turismos (Archivo estático local)
    all_events.extend(load_static_calendars())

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