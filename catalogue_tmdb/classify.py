from __future__ import annotations

import re
import unicodedata
from typing import Any


def _plain(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).casefold()
    return "".join(char for char in value if not unicodedata.combining(char))


def _estimate(value: Any, method: str, clues: list[str], confidence: str) -> dict[str, Any]:
    return {"valeur": value, "source": "estimé", "methode": method,
            "indices": clues, "confiance": confidence}


ERA_PATTERNS = (
    ("prehistoire", r"\b(prehisto|prehistor|stone age)"),
    ("antiquite", r"\b(antiquit|ancient rom|roman empire|greek myth|egyptian|egyptien)"),
    ("moyen_age", r"\b(medieval|middle ages|moyen.age|chevalier|knight)"),
    ("renaissance", r"\b(renaissance|16th century|xvie siecle)"),
    ("xvii_xviii", r"\b(17th century|18th century|xviie|xviiie)"),
    ("xixe", r"\b(19th century|xixe|victorian|western|far west|wild west)"),
    ("futur", r"\b(future|futur|cyberpunk|post.apocalyp|dystopi|space travel|voyage spatial)"),
)

CLOTHING_PATTERNS = (
    ("western", r"\b(western|cowboy|far west|wild west)"),
    ("historique", r"\b(period drama|costume drama|medieval|victorian|historical costume|epoque historique)"),
    ("futuriste", r"\b(cyberpunk|futurist|science fiction|science.fiction|space suit)"),
    ("militaire", r"\b(military|militaire|soldier|uniforme? militaire)"),
    ("sportif", r"\b(sport|athlet|football|basketball|tennis)"),
    ("retro", r"\b(retro|vintage|70s fashion|80s fashion|90s fashion)"),
    ("fantaisie", r"\b(fantasy|fantaisie|elf|wizard|sorcier)"),
)

MUSIC_PATTERNS = (
    ("jazz", r"\b(jazz|swing|bebop)"),
    ("rock", r"\b(rock|punk|metal|grunge)"),
    ("hip_hop", r"\b(hip.hop|rap|trap music)"),
    ("electro", r"\b(electronic music|electro|techno|house music|synthwave)"),
    ("classique", r"\b(classical music|musique classique|opera|symphon)"),
    ("country", r"\b(country music|bluegrass)"),
    ("pop", r"\b(pop music|pop star|pop singer|musical|comedie musicale)"),
)


def classify(genres: list[dict], keywords: list[dict], titles: dict, synopses: dict) -> dict[str, dict]:
    genre_ids = {item.get("id") for item in genres}
    genre_names = {_plain(str(item.get("name") or item.get("nom") or "")) for item in genres}
    keyword_names = [str(item.get("name") or item.get("nom") or "") for item in keywords]
    text = _plain(" ".join(keyword_names + [str(value or "") for value in titles.values()]
                           + [str(value or "") for value in synopses.values()]))

    if genre_ids & {27, 53, 80, 9648} or genre_names & {"horreur", "thriller", "crime", "mystere"}:
        moments = _estimate(["soir", "nuit"], "genres_v1", ["horreur/thriller/crime/mystère"], "moyenne")
    elif genre_ids & {16, 10751, 10762} or genre_names & {"animation", "famille", "kids"}:
        moments = _estimate(["matin", "apres_midi"], "genres_v1", ["animation/famille"], "moyenne")
    elif genre_ids & {12, 35, 99} or genre_names & {"aventure", "comedie", "documentaire"}:
        moments = _estimate(["apres_midi", "soir"], "genres_v1", ["aventure/comédie/documentaire"], "moyenne")
    else:
        moments = _estimate(["soir"], "defaut_v1", [], "faible")

    era = None
    for value, pattern in ERA_PATTERNS:
        match = re.search(pattern, text)
        if match:
            era = _estimate(value, "mots_cles_synopsis_v1", [match.group(0)], "forte")
            break
    if era is None:
        year_match = re.search(r"(?<!\d)(1[5-9]\d{2}|20\d{2}|21\d{2})(?!\d)", text)
        if year_match:
            year = int(year_match.group(1))
            category = "futur" if year > 2030 else "contemporain" if year >= 2000 else f"annees_{year // 10 * 10}"
            era = _estimate(category, "annee_dans_texte_v1", [year_match.group(1)], "moyenne")
        elif genre_ids & {14, 10765}:
            era = _estimate("imaginaire", "genre_v1", ["fantastique"], "faible")
        elif genre_ids & {878}:
            era = _estimate("futur", "genre_v1", ["science-fiction"], "faible")
        else:
            era = _estimate("contemporain", "defaut_v1", [], "faible")

    clothing = None
    for value, pattern in CLOTHING_PATTERNS:
        match = re.search(pattern, text)
        if match:
            clothing = _estimate(value, "mots_cles_synopsis_v1", [match.group(0)], "forte")
            break
    if clothing is None:
        if era["valeur"] in {"prehistoire", "antiquite", "moyen_age", "renaissance", "xvii_xviii", "xixe"} or \
                str(era["valeur"]).startswith("annees_"):
            clothing = _estimate("historique", "epoque_estimee_v1", [str(era["valeur"])], "faible")
        elif era["valeur"] == "futur":
            clothing = _estimate("futuriste", "epoque_estimee_v1", ["futur"], "faible")
        elif era["valeur"] == "imaginaire":
            clothing = _estimate("fantaisie", "epoque_estimee_v1", ["imaginaire"], "faible")
        else:
            clothing = _estimate("contemporain", "defaut_v1", [], "faible")

    music = None
    for value, pattern in MUSIC_PATTERNS:
        match = re.search(pattern, text)
        if match:
            music = _estimate(value, "mots_cles_synopsis_v1", [match.group(0)], "moyenne")
            break
    if music is None:
        if genre_ids & {10402}:
            music = _estimate("pop", "genre_v1", ["musique"], "faible")
        elif genre_ids & {27, 53}:
            music = _estimate("ambient", "genre_v1", ["horreur/thriller"], "faible")
        elif genre_ids & {12, 28, 14, 16, 878, 10765}:
            music = _estimate("orchestral", "genre_v1", ["action/aventure/fantastique/animation"], "faible")
        elif genre_ids & {35, 10749}:
            music = _estimate("pop", "genre_v1", ["comédie/romance"], "faible")
        else:
            music = _estimate("instrumental", "defaut_v1", [], "faible")

    return {"moments_conseilles": moments, "epoque_representee": era,
            "esthetique_vestimentaire_suggeree": clothing,
            "ambiance_musicale_suggeree": music}
