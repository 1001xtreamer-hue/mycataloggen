#!/usr/bin/env python3
"""Generate static Stremio/Nuvio catalog files from Kitsu or TMDB.

  python generate.py kitsu fall 2026
  python generate.py tmdb fall 2026 --language ko

TMDB needs your API key in the TMDB_API_KEY environment variable.
"""
import argparse, json, os, time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

OUT = Path("anime-static")
SEASONS = ["winter", "spring", "summer", "fall"]
DATES = {"winter": ("01-01", "03-31"), "spring": ("04-01", "06-30"),
         "summer": ("07-01", "09-30"), "fall": ("10-01", "12-31")}
ALLOWED_RATINGS = {
    "G",
    "PG",
    "PG-13",
    "TV-Y7"
}
ALLOWED_MOVIE_RATINGS = {
    "G",
    "PG",
    "PG-13"
}
ALLOWED_TV_RATINGS = {
    "TV-Y",
    "TV-Y7",
    "TV-G",
    "TV-PG",
    "TV-14"
}

CONFIG_FILE = Path("filters.json")
CONFIG = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig")) if CONFIG_FILE.exists() else {}

def get_json(url, params):
    print("Request > get_json > url:", f"{url}?{urlencode(params)}")
    req = Request(f"{url}?{urlencode(params)}", headers={
        "User-Agent": "catalog-generator/1.0",
        "Accept": "application/json, application/vnd.api+json"})
    with urlopen(req, timeout=20) as res:
        return json.load(res)

def meta(id_, kind, name, poster, description):
    m = {"id": id_, "type": kind, "name": name, "description": description or ""}
    if poster:
        m["poster"] = poster
    return m

def is_anime_allowed(anime):
    attributes = anime.get("attributes", {})
    age_rating = attributes.get("ageRating")
    age_rating_guide = attributes.get("ageRatingGuide")
    nsfw = attributes.get("nsfw")
    # Exclude missing or empty values
    if not age_rating:
        return False
    if not age_rating_guide:
        return False
    if nsfw is None:
        return False
    # Exclude NSFW
    if nsfw is True:
        return False
    # Only allow selected age ratings
    if age_rating not in ALLOWED_RATINGS:
        return False
    return True

def from_kitsu(kind, season, year, limit):
    metas = []
    alert_error = ""
    try:
        print("Request from_kitsu Start...")
        for offset in range(0, limit, 20):
            data = get_json("https://kitsu.app/api/edge/anime", {
                "filter[season]": season, "filter[seasonYear]": year,
                "filter[subtype]": "movie" if kind == "movie" else "TV", #"TV,ONA",
                "sort": "-startDate", "page[limit]": 20, "page[offset]": offset,
                **CONFIG.get("kitsu", {}),
            })["data"]
            for item in data:
                if is_anime_allowed(item):
                    a = item["attributes"]
                    print("Request Result > canonicalTitle:", a["canonicalTitle"])
                    metas.append(meta(f"kitsu:{item['id']}", kind, a["canonicalTitle"],
                                    (a.get("posterImage") or {}).get("medium"), a.get("synopsis")))
            if len(data) < 20:
                break
        return metas[:limit]
    except Exception as error:
        alert_error = error
        return metas[:limit]
    finally:
        if alert_error != "":
            print("Request from_kitsu Done with Exception:", alert_error)
        else:
            print("Request from_kitsu Done.")

def main():
    p = argparse.ArgumentParser(description="Generate season catalog files")
    p.add_argument("source", choices=["kitsu", "tmdb"])
    p.add_argument("season", choices=SEASONS)
    p.add_argument("year", type=int)
    p.add_argument("--limit", type=int, default=60, help="titles per list (max 99)")
    p.add_argument("--language", help="TMDB only: original language, e.g. ko, ja, en")
    args = p.parse_args()
    limit = max(1, min(args.limit, 99))
    prefix = "anime" if args.source == "kitsu" else "tmdb"

    print("main app started...")
    for kind in ("series", "movie"):
        print(f"main app run for {args.source} with {kind} type.")
        if args.source == "kitsu":
            metas = from_kitsu(kind, args.season, args.year, limit)
        else:
            print("Request Exception: not supported yet!")
  
    print(f"main app started completed.")

if __name__ == "__main__":
    main()
    