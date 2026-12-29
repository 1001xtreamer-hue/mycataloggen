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

OUT1 = Path("anime-static")
OUT2 = Path("non-anime-static")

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
        for offset in range(0, limit, 20):
            data = get_json("https://kitsu.app/api/edge/anime", {
                "filter[season]": season, "filter[seasonYear]": year,
                "filter[subtype]": "movie" if kind == "movie" else "TV", #"TV,ONA",
                "sort": "-startDate", "page[limit]": 20, "page[offset]": offset,
                **CONFIG.get("kitsu", {}),
            })["data"]
            for item in data:
                a = item["attributes"]
                if is_anime_allowed(item):
                    print("Request Result from_kitsu > canonicalTitle:", a["canonicalTitle"])
                    metas.append(meta(f"kitsu:{item['id']}", kind, a["canonicalTitle"],
                                    (a.get("posterImage") or {}).get("medium"), a.get("synopsis")))
                else:
                    print("Request Result > not safe > canonicalTitle:", a["canonicalTitle"])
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

def get_tv_ratings(tv_id):
    api = "https://api.themoviedb.org/3"
    params = {}
    response = get_json(f"{api}/tv/{tv_id}/content_ratings", params)
    response.raise_for_status()
    data = response.json()
    return data.get("results", [])

def is_tv_allowed(tv):
    if tv.get("adult") is True:
        return False
    ratings = get_tv_ratings(tv["id"])
    # Find rating for selected country
    country_rating = next(
        (
            item.get("rating")
            for item in ratings
            if item.get("iso_3166_1") == "US"
        ),
        None
    )
    # Exclude missing or unsupported ratings
    if not country_rating:
        return False
    return country_rating in ALLOWED_TV_RATINGS

def from_tmdb(kind, season, year, limit, language):
    alert_error = ""
    try:
        print("Request from_tmdb Start...")
        key = os.environ.get("TMDB_API_KEY")
        if not key:
            raise SystemExit("Set TMDB_API_KEY first.")
        api = "https://api.themoviedb.org/3"
        tmdb_type = "movie" if kind == "movie" else "tv"
        date_field = "primary_release_date" if kind == "movie" else "first_air_date"
        start, end = DATES[season]
        metas, page = [], 1
        while len(metas) < limit:
            params = {"api_key": key, "sort_by": "popularity.desc", "page": page,
                    "include_adult": "false",
                    "certification.lte": "PG-13",
                    "certification_country": "US",
                    f"{date_field}.gte": f"{year}-{start}",
                    f"{date_field}.lte": f"{year}-{end}"}
            params.update(CONFIG.get(f"tmdb_{kind}", {}))
            if language:
                params["with_original_language"] = language
            data = get_json(f"{api}/discover/{tmdb_type}", params)
            for item in data["results"]:
                if tmdb_type == "movie" and item.get("adult") is False:
                    continue  # skip 
                if tmdb_type != "movie" and not is_tv_allowed(item):
                    continue  # skip 
                ids = get_json(f"{api}/{tmdb_type}/{item['id']}/external_ids", {"api_key": key})
                if not ids.get("imdb_id"):
                    continue  # skip titles without an IMDb ID
                path = item.get("poster_path")
                print("Request Result from_tmdb > canonicalTitle:", item.get("title"))
                metas.append(meta(ids["imdb_id"], kind, item.get("title") or item.get("name"),
                                f"https://image.tmdb.org/t/p/w500{path}" if path else None,
                                item.get("overview")))
                if len(metas) >= limit:
                    break
            if page >= data["total_pages"]:
                break
            page += 1
            time.sleep(0.25)
        return metas
    except Exception as error:
        alert_error = error
        return []
    finally:
        if alert_error != "":
            print("Request from_tmdb Done with Exception:", alert_error)
        else:
            print("Request from_tmdb Done.")

def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

def season_order(label):
    name, year = label.split()
    return int(year), SEASONS.index(name.lower())

def rebuild_manifest(source):
    """List every season file that exists, newest first."""
    catalogs = []
    folderpath = OUT1 if source == "kitsu" else OUT2
    for folder in sorted(folderpath.glob("catalog/*/*")):
        if not folder.is_dir():
            continue
        kind, cid = folder.parent.name, folder.name
        labels = sorted((f.stem.split("=", 1)[1] for f in folder.glob("genre=*.json")),
                        key=season_order, reverse=True)
        if not labels:
            continue
        # default list = newest season
        newest = folder / f"genre={labels[0]}.json"
        (folder.parent / f"{cid}.json").write_text(newest.read_text(encoding="utf-8"), encoding="utf-8")
        name = "Anime" if cid.startswith("anime") else ("Movies" if kind == "movie" else "Series")
        catalogs.append({"type": kind, "id": cid, "name": f"{name} by Season",
                         "extra": [{"name": "genre", "options": labels}]})
    write(folderpath / "manifest.json", {
        "id": "community.anime.seasons.static", "version": f"1.0.{int(time.time())}",
        "name": "Anime Seasons", "description": "Titles by season",
        "resources": ["catalog"], "types": sorted({c["type"] for c in catalogs}),
        "idPrefixes": ["kitsu:", "tt"], "catalogs": catalogs})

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
            metas = from_tmdb(kind, args.season, args.year, limit, args.language)
        if not metas:
            print(f"No {kind} results, nothing written")
            continue
        label = f"{args.season.title()} {args.year}"
        if args.source == "kitsu":
            write(OUT1 / "catalog" / kind / f"{prefix}-{kind}" / f"genre={label}.json", {"metas": metas})
        else:
            write(OUT2 / "catalog" / kind / f"{prefix}-{kind}" / f"genre={label}.json", {"metas": metas})
        print(f"{kind}: {len(metas)} titles")
    rebuild_manifest(args.source)
    print(f"main app started completed. Upload the contents of {OUT1 if args.source == "kitsu" else OUT2}/")

if __name__ == "__main__":
    main()
