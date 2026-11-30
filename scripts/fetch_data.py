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

from bs4 import BeautifulSoup

def fetch_formula_e_standings(year: int) -> list:
    """Obtiene la clasificación de pilotos de Formula E desde la tabla de estadísticas de Wikipedia ES."""
    standings = []
    prev_year = year - 1
    short_year = str(year)[-2:]
    urls = [
        f"https://es.wikipedia.org/wiki/Campeonato_Mundial_{prev_year}-{short_year}_de_F%C3%B3rmula_E",
        f"https://es.wikipedia.org/wiki/Campeonato_Mundial_{year}_de_F%C3%B3rmula_E",
    ]

    for url in urls:
        try:
            resp = requests.get(url, headers={"User-Agent": "MotorsportTrackerBot/1.0"}, timeout=15)
            if resp.status_code != 200:
                continue

            soup = BeautifulSoup(resp.text, "html.parser")
            target_table = None

            # Buscamos específicamente la sección "Estadísticas del Campeonato de Pilotos"
            for heading in soup.find_all(["h2", "h3", "h4"]):
                title_text = heading.get_text(" ", strip=True).lower()
                if "estadísticas del campeonato de pilotos" in title_text:
                    tbl = heading.find_next("table", class_="wikitable")
                    if tbl:
                        target_table = tbl
                        break

            # Fallback por si cambia ligeramente el título de la sección
            if not target_table:
                for tbl in soup.find_all("table", class_="wikitable"):
                    hdrs = [th.get_text(" ", strip=True).lower() for th in tbl.find_all("th")]
                    if "piloto" in hdrs and "equipo" in hdrs and "puntos" in hdrs:
                        target_table = tbl
                        break

            if not target_table:
                continue

            # Identificar índices de columnas en la cabecera
            header_cells = target_table.find("tr").find_all(["th", "td"])
            headers = [c.get_text(" ", strip=True).lower() for c in header_cells]

            pos_idx = next((i for i, h in enumerate(headers) if "pos" in h), 0)
            driver_idx = next((i for i, h in enumerate(headers) if "piloto" in h), 1)
            team_idx = next((i for i, h in enumerate(headers) if "equipo" in h), 2)
            pts_idx = next((i for i, h in enumerate(headers) if "puntos" in h), -1)

            for row in target_table.find_all("tr")[1:]:
                cols = [td.get_text(" ", strip=True) for td in row.find_all(["td", "th"])]
                if len(cols) <= max(pos_idx, driver_idx, team_idx):
                    continue

                pos_str = re.sub(r"[^0-9]", "", cols[pos_idx])
                if not pos_str:
                    continue

                driver_name = re.sub(r"\[.*?\]", "", cols[driver_idx]).strip()
                team_name = re.sub(r"\[.*?\]", "", cols[team_idx]).strip()

                pts_raw = cols[pts_idx] if pts_idx != -1 and pts_idx < len(cols) else cols[-1]
                pts_match = re.search(r"\d+(?:[.,]\d+)?", pts_raw)
                if not driver_name or not pts_match:
                    continue

                points_val = float(pts_match.group(0).replace(",", "."))

                standings.append({
                    "position": int(pos_str),
                    "driver": driver_name,
                    "team": team_name if team_name else "Formula E",
                    "points": points_val,
                })

            if standings:
                standings.sort(key=lambda x: (-x["points"], x["position"]))
                for idx, entry in enumerate(standings, start=1):
                    entry["position"] = idx

                print(f"[OK] Clasificación Formula E: {len(standings)} pilotos.")
                return standings
        except Exception as e:
            print(f"[AVISO] Error parseando Formula E en {url}: {e}")

    print("[AVISO] Clasificación Formula E no disponible.")
    return []


def fetch_motogp_standings(year: int) -> list:
    """Obtiene la clasificación de MotoGP desde la API pública de Pulselive."""
    standings = []
    try:
        seasons_resp = requests.get(
            "https://api.motogp.pulselive.com/motogp/v1/results/seasons",
            headers=HEADERS,
            timeout=15,
        )
        if seasons_resp.status_code != 200:
            print(f"[AVISO] MotoGP seasons HTTP {seasons_resp.status_code}")
            return []

        seasons = seasons_resp.json()
        season_obj = next((s for s in seasons if s.get("year") == year), None)
        if not season_obj and seasons:
            season_obj = next((s for s in seasons if s.get("current")), seasons[0])
        if not season_obj:
            return []

        season_id = season_obj["id"]

        cats_resp = requests.get(
            f"https://api.motogp.pulselive.com/motogp/v1/results/categories?seasonUuid={season_id}",
            headers=HEADERS,
            timeout=15,
        )
        if cats_resp.status_code != 200:
            return []

        cats = cats_resp.json()
        motogp_cat = next((c for c in cats if "motogp" in c.get("name", "").lower()), None)
        if not motogp_cat:
            return []

        cat_id = motogp_cat["id"]

        st_resp = requests.get(
            f"https://api.motogp.pulselive.com/motogp/v1/results/standings?seasonUuid={season_id}&categoryUuid={cat_id}",
            headers=HEADERS,
            timeout=15,
        )
        if st_resp.status_code != 200:
            print(f"[AVISO] Clasificación MotoGP HTTP {st_resp.status_code}")
            return []

        data = st_resp.json()
        entries = data.get("classification", []) if isinstance(data, dict) else data
        for idx, entry in enumerate(entries):
            rider = entry.get("rider", {})
            team = entry.get("team", {})
            constructor = entry.get("constructor", {})
            team_name = team.get("name") or constructor.get("name") or "-"

            standings.append({
                "position": int(entry.get("position") or (idx + 1)),
                "driver": rider.get("full_name") or f"{rider.get('name', '')} {rider.get('surname', '')}".strip(),
                "team": team_name,
                "points": float(entry.get("points") or 0),
            })

        print(f"[OK] Clasificación MotoGP: {len(standings)} pilotos.")
    except Exception as e:
        print(f"[AVISO] Clasificación MotoGP omitida: {e}")
    return standings


def fetch_nascar_standings(year: int) -> list:
    """Obtiene la clasificación de NASCAR Cup Series desde el feed de puntos oficial."""
    standings = []
    # 1. Intentar primero el feed directo de puntos de la temporada
    direct_urls = [
        f"https://cf.nascar.com/cacher/{year}/1/points-feed.json",
        f"https://cf.nascar.com/live/feeds/series_1/points-feed.json",
    ]

    # 2. Además, buscamos el race_id de la última carrera disputada en race_list_basic.json
    try:
        r_list = requests.get(f"https://cf.nascar.com/cacher/{year}/race_list_basic.json", headers=HEADERS, timeout=15)
        if r_list.status_code == 200:
            races = r_list.json().get("series_1", [])
            # Filtramos carreras ya terminadas (winner_driver_id > 0 o fecha pasada)
            finished = [r for r in races if r.get("winner_driver_id") or r.get("race_id")]
            if finished:
                # Cogemos la última con ganador registrado, o la última de la lista
                with_winner = [r for r in finished if r.get("winner_driver_id")]
                last_race = with_winner[-1] if with_winner else finished[0]
                race_id = last_race.get("race_id")
                if race_id:
                    direct_urls.insert(0, f"https://cf.nascar.com/cacher/{year}/1/{race_id}/points-feed.json")
    except Exception:
        pass

    for url in direct_urls:
        try:
            resp = requests.get(url, headers=HEADERS, timeout=15)
            if resp.status_code != 200 or not resp.text.strip():
                continue

            data = resp.json()
            rows = data if isinstance(data, list) else (data.get("standings") or data.get("vehicles") or [])
            if not rows:
                continue

            for idx, r in enumerate(rows):
                driver_name = r.get("driver_name") or r.get("full_name") or "Piloto"
                driver_name = re.sub(r"\s*\([A-Z]\)$", "", driver_name).strip()
                team_name = r.get("team_name") or r.get("car_manufacturer") or "-"
                car_num = r.get("car_number")
                if car_num and team_name != "-":
                    team_name = f"#{car_num} {team_name}"

                standings.append({
                    "position": int(r.get("points_position") or r.get("position") or (idx + 1)),
                    "driver": driver_name,
                    "team": team_name,
                    "points": float(r.get("points") or r.get("driver_points") or 0),
                })

            standings.sort(key=lambda x: x["position"])
            print(f"[OK] Clasificación NASCAR: {len(standings)} pilotos.")
            return standings
        except Exception:
            continue

    print("[AVISO] Clasificación NASCAR no disponible todavía.")
    return []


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
            title = (r.get("name") or f"{category} Ronda {idx + 1}").strip()
            circuit_name = (r.get("circuit") or r.get("location") or "Circuito oficial").strip()
            location_name = (r.get("location") or "").strip()

            full_circuit = (
                f"{circuit_name} ({location_name})"
                if location_name and location_name.lower() not in circuit_name.lower()
                else circuit_name
            )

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
                    "circuit": full_circuit,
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
            title = (r.get("race_name") or f"NASCAR Ronda {idx + 1}").strip()
            circuit = (r.get("track_name") or "Óvalo NASCAR").strip()
            raw_dt = r.get("date_scheduled") or r.get("race_date")
            iso_dt = to_utc_iso(raw_dt, default_tz=nascar_tz)
            if not iso_dt:
                continue

            events.append({
                "id": f"nascar_{year}_{idx}_{slugify(title)}",
                "category": "NASCAR",
                "title": title,
                "circuit": circuit,
                "sessions": [
                    {
                        "id": f"nascar_{year}_{idx}_race",
                        "name": "Carrera",
                        "startUtc": iso_dt,
                    }
                ],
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

    # 2. NASCAR (Feed oficial JSON con conversión ET -> UTC y solo carreras)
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
            "MotoGP": fetch_motogp_standings(current_year),
            "NASCAR": fetch_nascar_standings(current_year),
            "Formula E": fetch_formula_e_standings(current_year),
        },
    }

    with open("datos.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"\nGuardado datos.json con un total de {len(all_events)} eventos.")


if __name__ == "__main__":
    main()