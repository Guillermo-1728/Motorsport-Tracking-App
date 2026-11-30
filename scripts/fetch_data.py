import json
import os
import re
import requests
from bs4 import BeautifulSoup
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from dateutil import parser as date_parser

NOW_UTC = datetime.now(timezone.utc)
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MotorsportTrackingApp/1.0",
    "Accept": "application/json",
}

CATEGORY_CIRCUIT_OVERRIDES = {
    ("Formula E", "madrid"): "Circuito del Jarama (Madrid)",
    ("F1", "madrid"): "Circuito de Madring (Madrid)",
    ("F2", "madrid"): "Circuito de Madring (Madrid)",
    ("F3", "madrid"): "Circuito de Madring (Madrid)",
    ("MotoGP", "le mans"): "Circuito de Bugatti (Le Mans)",
    ("WEC", "le mans"): "Circuit de la Sarthe (Le Mans)",
    ("Formula E", "monaco"): "Circuito de Mónaco (Montecarlo)",
    ("Formula E", "misano"): "Misano World Circuit Marco Simoncelli",
    ("Formula E", "portland"): "Portland International Raceway",
    ("Formula E", "shanghai"): "Circuito Internacional de Shanghái",
    ("Formula E", "sao paulo"): "Circuito Urbano de São Paulo (Anhembi)",
    ("Formula E", "mexico"): "Autódromo Hermanos Rodríguez (México)",
    ("Formula E", "miami"): "Miami International Autodrome (Miami)",
}

CIRCUIT_NORMALIZER = {
    "bahrain": "Circuito Internacional de Baréin (Sakhir)",
    "sakhir": "Circuito Internacional de Baréin (Sakhir)",
    "jeddah": "Circuito de la Corniche de Yeda",
    "saudi": "Circuito de la Corniche de Yeda",
    "melbourne": "Circuito de Albert Park (Melbourne)",
    "albert park": "Circuito de Albert Park (Melbourne)",
    "suzuka": "Circuito de Suzuka",
    "shanghai": "Circuito Internacional de Shanghái",
    "miami": "Miami International Autodrome (Miami)",
    "imola": "Autodromo Enzo e Dino Ferrari (Imola)",
    "monaco": "Circuito de Mónaco (Montecarlo)",
    "monte carlo": "Circuito de Mónaco (Montecarlo)",
    "montreal": "Circuito Gilles Villeneuve (Montreal)",
    "gilles villeneuve": "Circuito Gilles Villeneuve (Montreal)",
    "barcelona": "Circuit de Barcelona-Catalunya",
    "catalunya": "Circuit de Barcelona-Catalunya",
    "spielberg": "Red Bull Ring (Spielberg)",
    "red bull ring": "Red Bull Ring (Spielberg)",
    "silverstone": "Circuito de Silverstone",
    "hungaroring": "Hungaroring (Budapest)",
    "budapest": "Hungaroring (Budapest)",
    "spa": "Circuito de Spa-Francorchamps",
    "zandvoort": "Circuito de Zandvoort",
    "monza": "Autodromo Nazionale di Monza",
    "baku": "Circuito Callejero de Bakú",
    "singapore": "Circuito Urbano Marina Bay (Singapur)",
    "marina bay": "Circuito Urbano Marina Bay (Singapur)",
    "austin": "Circuito de las Américas (Austin)",
    "americas": "Circuito de las Américas (Austin)",
    "mexico": "Autódromo Hermanos Rodríguez (México)",
    "interlagos": "Autódromo José Carlos Pace (Interlagos)",
    "sao paulo": "Autódromo José Carlos Pace (Interlagos)",
    "las vegas": "Circuito Callejero de Las Vegas",
    "lusail": "Circuito Internacional de Lusail",
    "qatar": "Circuito Internacional de Lusail",
    "yas marina": "Circuito Yas Marina (Abu Dabi)",
    "abu dhabi": "Circuito Yas Marina (Abu Dabi)",
    "madrid": "Circuito de Madring (Madrid)",
    "jarama": "Circuito del Jarama (Madrid)",
    "portimao": "Autódromo Internacional do Algarve (Portimão)",
    "mugello": "Autódromo Internacional del Mugello",
    "jerez": "Circuito de Jerez-Ángel Nieto",
    "le mans": "Circuito de Bugatti (Le Mans)",
    "assen": "TT Circuit Assen",
    "sachsenring": "Sachsenring",
    "misano": "Misano World Circuit Marco Simoncelli",
    "aragon": "MotorLand Aragón",
    "phillip island": "Circuito de Phillip Island",
    "sepang": "Circuito Internacional de Sepang",
    "buriram": "Circuito Internacional de Chang (Buriram)",
    "valencia": "Circuito Ricardo Tormo (Valencia)",
    "indianapolis": "Indianapolis Motor Speedway",
    "long beach": "Circuito Callejero de Long Beach",
    "laguna seca": "WeatherTech Raceway Laguna Seca",
    "road america": "Road America",
    "mid-ohio": "Mid-Ohio Sports Car Course",
    "toronto": "Exhibition Place (Toronto)",
    "st. petersburg": "Circuito Callejero de San Petersburgo",
    "barber": "Barber Motorsports Park",
    "detroit": "Circuito Callejero de Detroit",
    "portland": "Portland International Raceway",
    "milwaukee": "Milwaukee Mile",
    "nashville": "Nashville Superspeedway",
    "diriyah": "Circuito Callejero de Diriyah",
    "tokyo": "Circuito Urbano de Tokio",
    "berlin": "Circuito del Aeropuerto de Tempelhof (Berlín)",
    "london": "Circuito ExCeL de Londres",
}


def normalize_circuit_name(category: str, title: str, circuit: str, location: str) -> str:
    combined = f"{title} {circuit} {location}".lower()

    # 1. Comprobar excepciones específicas por categoría (ej. Madrid en Formula E vs F1)
    for (cat, key), official_name in CATEGORY_CIRCUIT_OVERRIDES.items():
        if cat == category and key in combined:
            return official_name

    # 2. Comprobar diccionario general
    for key, official_name in CIRCUIT_NORMALIZER.items():
        if key in combined:
            return official_name

    if location and location.lower() not in circuit.lower():
        return f"{circuit} ({location})"
    return circuit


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

WIKI_STANDINGS_CONFIG = {
    "Formula E": {
        "urls": [
            "https://es.wikipedia.org/wiki/Campeonato_Mundial_{prev_year}-{short_year}_de_F%C3%B3rmula_E",
            "https://es.wikipedia.org/wiki/Campeonato_Mundial_{year}_de_F%C3%B3rmula_E",
        ],
        "headings": ["estadísticas del campeonato de pilotos"],
        "default_team": "Formula E",
        "has_team_col": True,
        "pts_from_end": False,
        "keep_tied_pos": False,
    },
    "F2": {
        "urls": [
            "https://en.wikipedia.org/wiki/{year}_Formula_2_Championship",
        ],
        "headings": ["drivers' championship standings", "drivers' championship"],
        "default_team": "Formula 2",
        "has_team_col": False,
        "pts_from_end": True,
        "keep_tied_pos": False,
    },
    "F3": {
        "urls": [
            "https://en.wikipedia.org/wiki/{year}_Formula_3_Championship",
        ],
        "headings": ["drivers' championship standings", "drivers' championship"],
        "default_team": "Formula 3",
        "has_team_col": False,
        "pts_from_end": True,
        "keep_tied_pos": False,
    },
    "IndyCar": {
        "urls": [
            "https://en.wikipedia.org/wiki/{year}_IndyCar_Series",
        ],
        "headings": ["driver standings"],
        "default_team": "IndyCar",
        "has_team_col": False,
        "pts_from_end": True,
        "keep_tied_pos": False,
    },
    "WEC": {
        "urls": [
            "https://en.wikipedia.org/wiki/{year}_FIA_World_Endurance_Championship",
        ],
        "headings": ["hypercar world endurance drivers' championship", "hypercar"],
        "default_team": "Hypercar",
        "has_team_col": True,
        "pts_from_end": True,
        "keep_tied_pos": True,
    },
    "Supercars": {
        "urls": [
            "https://en.wikipedia.org/wiki/{year}_Supercars_Championship",
        ],
        "headings": ["driver's championship", "drivers' championship"],
        "default_team": "Supercars",
        "has_team_col": False,
        "pts_from_end": True,
        "keep_tied_pos": False,
    },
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


def fetch_wikipedia_standings(category: str, year: int) -> list:
    cfg = WIKI_STANDINGS_CONFIG.get(category)
    if not cfg:
        return []

    prev_year = year - 1
    short_year = str(year)[-2:]
    standings = []

    for raw_url in cfg["urls"]:
        url = raw_url.format(year=year, prev_year=prev_year, short_year=short_year)
        try:
            resp = requests.get(url, headers={"User-Agent": "MotorsportTrackerBot/1.0"}, timeout=15)
            if resp.status_code != 200:
                continue

            soup = BeautifulSoup(resp.text, "html.parser")
            target_table = None

            if category == "WEC":
                h_tag = soup.find(id=re.compile(r"Hypercar.*Drivers", re.I))
                if h_tag:
                    target_table = h_tag.find_next("table", class_="wikitable")

            if not target_table:
                for heading in soup.find_all(["h2", "h3", "h4"]):
                    title_text = heading.get_text(" ", strip=True).lower()
                    if any(h in title_text for h in cfg["headings"]):
                        tbl = heading.find_next("table", class_="wikitable")
                        if tbl and len(tbl.find_all("tr")) > 5:
                            target_table = tbl
                            break

            if not target_table:
                continue

            first_row_cells = target_table.find("tr").find_all(["th", "td"])
            headers = [c.get_text(" ", strip=True).lower() for c in first_row_cells]
            pts_idx = next((i for i, h in enumerate(headers) if "puntos" in h or h in ("pts", "points")), -1)

            seen_drivers = set()
            last_pos = None
            last_pts = None

            for row in target_table.find_all("tr"):
                if not row.find("td"):
                    continue

                cells = row.find_all(["td", "th"])
                cols = [td.get_text(" ", strip=True) for td in cells]
                if len(cols) < 3:
                    continue

                first_col_digits = re.sub(r"[^0-9]", "", cols[0])

                if first_col_digits and len(cols) >= 4:
                    current_pos = int(first_col_digits)
                    d_idx = 1
                    t_idx = 2

                    if cfg.get("pts_from_end"):
                        pts_raw = cols[-1]
                    else:
                        pts_raw = cols[pts_idx] if 0 <= pts_idx < len(cols) else cols[-1]

                    pts_match = re.search(r"\d+(?:[.,]\d+)?", pts_raw)
                    if not pts_match:
                        continue
                    current_pts = float(pts_match.group(0).replace(",", "."))

                    last_pos = current_pos
                    last_pts = current_pts
                elif cfg.get("keep_tied_pos") and last_pos is not None and last_pts is not None:
                    current_pos = last_pos
                    current_pts = last_pts
                    d_idx = 0
                    t_idx = 1
                else:
                    continue

                if d_idx >= len(cols):
                    continue

                driver_name = re.sub(r"\[.*?\]", "", cols[d_idx]).strip()
                driver_name = re.sub(r"\s*\([A-Z]{2,3}\)$", "", driver_name).strip()

                if (
                    not driver_name
                    or driver_name.lower() in ("pos", "pos.", "piloto", "driver", "pts", "points")
                    or driver_name in seen_drivers
                ):
                    continue

                team_name = cfg["default_team"]
                if cfg.get("has_team_col") and t_idx < len(cols):
                    t_clean = re.sub(r"\[.*?\]", "", cols[t_idx]).strip()
                    if t_clean and not t_clean.isdigit() and len(t_clean) > 2:
                        team_name = t_clean

                seen_drivers.add(driver_name)
                standings.append({
                    "position": current_pos,
                    "driver": driver_name,
                    "team": team_name,
                    "points": current_pts,
                })

            if standings:
                standings.sort(key=lambda x: (-x["points"], x["position"]))
                if not cfg.get("keep_tied_pos"):
                    for idx, entry in enumerate(standings, start=1):
                        entry["position"] = idx

                print(f"[OK] Clasificación {category}: {len(standings)} pilotos.")
                return standings
        except Exception as e:
            print(f"[AVISO] Error parseando {category} en {url}: {e}")

    print(f"[AVISO] Clasificación {category} no disponible.")
    return []


def fetch_motogp_standings(year: int) -> list:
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
    standings = []
    direct_urls = [
        f"https://cf.nascar.com/cacher/{year}/1/points-feed.json",
        f"https://cf.nascar.com/live/feeds/series_1/points-feed.json",
    ]

    try:
        r_list = requests.get(f"https://cf.nascar.com/cacher/{year}/race_list_basic.json", headers=HEADERS, timeout=15)
        if r_list.status_code == 200:
            races = r_list.json().get("series_1", [])
            finished = [r for r in races if r.get("winner_driver_id") or r.get("race_id")]
            if finished:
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

            full_circuit = normalize_circuit_name(category, title, circuit_name, location_name)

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

    for category, slug in SPORTSTIMES_SOURCES.items():
        all_events.extend(fetch_category_from_sportstimes(category, slug, current_year))

    all_events.extend(fetch_nascar(current_year))
    all_events.extend(load_static_calendars())

    all_events.sort(key=lambda ev: ev["sessions"][0]["startUtc"] if ev["sessions"] else "9999-12-31T23:59:59Z")

    standings_data = {
        "F1": fetch_f1_standings(),
        "MotoGP": fetch_motogp_standings(current_year),
        "NASCAR": fetch_nascar_standings(current_year),
    }

    for cat in WIKI_STANDINGS_CONFIG:
        standings_data[cat] = fetch_wikipedia_standings(cat, current_year)

    output = {
        "updatedAt": NOW_UTC.isoformat(),
        "events": all_events,
        "standings": standings_data,
    }

    with open("datos.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"\nGuardado datos.json con un total de {len(all_events)} eventos.")


if __name__ == "__main__":
    main()