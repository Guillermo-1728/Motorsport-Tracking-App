import json
import re
import requests
from datetime import datetime, timezone, timedelta
from dateutil import parser as date_parser

NOW_UTC = datetime.now(timezone.utc)
HEADERS = {
    "User-Agent": "MotorsportTrackingApp/1.0 (+https://github.com/Guillermo-1728/Motorsport-Tracking-App)"
}

# Repositorio open-source sportstimes/f1 (mantienen JSONs uniformes de todas las categorías)
# Estructura: https://raw.githubusercontent.com/sportstimes/f1/main/_db/{slug}/{year}.json
SPORTSTIMES_SOURCES = {
    "F1": "f1",
    "F2": "f2",
    "F3": "f3",
    "MotoGP": "motogp",
    "WEC": "wec",
    "IndyCar": "indycar",
    "Formula E": "fe",
    "NASCAR": "nascar",
    "IMSA": "imsa",
    "GTWC": "gtwc-america",
    "GTWCE": "gtwc-europe",
    "ELMS": "elms",
    "Supercars": "supercars",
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


def to_utc_iso(dt_str: str) -> str | None:
    if not dt_str:
        return None
    try:
        dt = date_parser.parse(dt_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return None


def fetch_f1_standings() -> list:
    standings = []
    try:
        res_st = requests.get(
            "https://api.jolpi.ca/ergast/f1/current/driverStandings.json",
            headers=HEADERS,
            timeout=15,
        ).json()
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
    return standings


def fetch_f1_fallback() -> list:
    """Respaldo oficial de Jolpica por si el JSON de F1 falla."""
    events = []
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
    except Exception as e:
        print(f"[ERROR] Fallback F1: {e}")
    return events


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


def main():
    current_year = NOW_UTC.year
    all_events = []

    for category, slug in SPORTSTIMES_SOURCES.items():
        cat_events = fetch_category_from_sportstimes(category, slug, current_year)
        # Si es F1 y falló sportstimes, usamos Jolpica como respaldo
        if category == "F1" and not cat_events:
            cat_events = fetch_f1_fallback()
        all_events.extend(cat_events)

    # Ordenar todos los eventos cronológicamente según su primera sesión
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