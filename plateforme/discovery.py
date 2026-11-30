"""Compact, read-only catalogue index and deterministic discovery tree."""
from __future__ import annotations

import json
from collections import Counter
from statistics import median
from typing import Any

from .catalogue import CatalogueRepository

BRAND = "MovieCard"
STEPS = [
    ("type", "Format", "Ce soir, tu es plutôt…", "Une grande histoire. Ou encore un épisode ?"),
    ("genre", "Genre", "Dans quel univers ?", "Suis ton envie. On s’occupe de la suite."),
    ("platform", "Plateformes", "On regarde où ?", "Ajoute tes plateformes, puis continue. Les accès gratuits comptent aussi."),
    ("language", "Langue originale", "Quelle langue te tente ?", "La langue de création du programme, pas celle du doublage."),
    ("year", "Année de sortie", "Un classique ou du nouveau ?", "Choisis une période de sortie, pas l’époque de l’histoire."),
    ("duration", "Durée", "Combien de temps devant toi ?", "Trouvons une histoire à la bonne mesure."),
    ("rating", "Note minimale", "La barre, on la met où ?", "Une note TMDB sur 10. Le classement reste celui de la popularité."),
    ("status", "Statut de la série", "Toute l’histoire, ou à suivre ?", "Le statut connu à la date du catalogue."),
    ("moment", "Moment conseillé", "C’est ton moment.", "Une suggestion d’ambiance, à adapter à ton envie."),
    ("era", "Époque représentée", "Voyager dans quelle époque ?", "Cette fois, on parle du monde de l’histoire."),
    ("clothing", "Esthétique vestimentaire", "Une esthétique qui te parle ?", "Des costumes d’époque aux silhouettes du futur."),
    ("music", "Ambiance musicale", "Et si on donnait le ton ?", "Une ambiance suggérée, pas une description de la bande originale."),
]
ESTIMATED = {"moment", "era", "clothing", "music"}
LABELS = {
    "type": {"film": "Film", "serie": "Série"},
    "year": {"2020": "Depuis 2020", "2010": "Années 2010", "2000": "Années 2000", "1990": "Années 1990", "1980": "Années 1980", "older": "Avant 1980"},
    "duration": {"short": "Moins de 90 min", "medium": "90 à 119 min", "long": "120 à 149 min", "epic": "150 min et plus"},
    "status": {"ended": "Terminée", "running": "En cours", "canceled": "Annulée", "planned": "À venir"},
    "moment": {"matin": "Le matin", "apres_midi": "L’après-midi", "soir": "Le soir", "nuit": "La nuit"},
    "era": {"contemporain": "Contemporain", "imaginaire": "Monde imaginaire", "futur": "Futur", "prehistoire": "Préhistoire", "antiquite": "Antiquité", "moyen_age": "Moyen Âge", "renaissance": "Renaissance", "xvii_xviii": "XVIIe – XVIIIe siècles", "xixe": "XIXe siècle"},
    "clothing": {"contemporain": "Contemporain", "historique": "Costumes d’époque", "fantaisie": "Fantaisie", "retro": "Rétro", "futuriste": "Futuriste", "sportif": "Sportif", "militaire": "Militaire", "western": "Western"},
    "music": {"orchestral": "Orchestral", "instrumental": "Instrumental", "pop": "Pop", "ambient": "Atmosphérique", "hip_hop": "Hip-hop", "classique": "Classique", "rock": "Rock", "electro": "Électro", "jazz": "Jazz", "country": "Country"},
    "language": {"fr": "Français", "en": "Anglais", "ja": "Japonais", "ko": "Coréen", "es": "Espagnol", "zh": "Mandarin", "cn": "Cantonais", "it": "Italien", "de": "Allemand", "pt": "Portugais", "hi": "Hindi", "ar": "Arabe", "ru": "Russe", "tr": "Turc", "th": "Thaï", "sv": "Suédois", "da": "Danois", "nl": "Néerlandais", "no": "Norvégien", "fi": "Finnois", "pl": "Polonais", "id": "Indonésien", "ta": "Tamoul", "te": "Télougou", "tl": "Tagalog", "vi": "Vietnamien", "he": "Hébreu", "uk": "Ukrainien", "el": "Grec", "fa": "Persan", "bn": "Bengali", "ms": "Malais", "cs": "Tchèque", "hu": "Hongrois", "ro": "Roumain", "ml": "Malayalam", "kn": "Kannada"},
}
PROVIDER_GROUPS = {1796: 8, 2100: 119, 2303: 531}
PROVIDER_NAMES = {8: "Netflix", 119: "Prime Video", 337: "Disney+", 531: "Paramount+"}
GENRE_NAMES = {10759: "Action & Aventure", 10762: "Jeunesse", 10764: "Télé-réalité", 10766: "Feuilleton", 10767: "Talk-show", 10763: "Actualités", 10768: "Guerre & Politique"}
STATUS = {"Ended": "ended", "Returning Series": "running", "In Production": "running", "Canceled": "canceled", "Planned": "planned"}


def _duration(value: Any, episodes: Any) -> float | None:
    if isinstance(value, (int, float)) and value > 0:
        return value
    values = [v for v in (episodes or []) if isinstance(v, (int, float)) and v > 0]
    return median(values) if values else None


def duration_bucket(value: float | None, kind: str) -> str | None:
    if value is None:
        return None
    if kind == "serie":
        return "short" if value <= 30 else "medium" if value <= 45 else "long" if value <= 60 else "epic"
    return "short" if value < 90 else "medium" if value < 120 else "long" if value < 150 else "epic"


class DiscoveryService:
    def __init__(self, repository: CatalogueRepository):
        self.repository = repository
        self.rows: list[dict] = []
        self.names = {key: dict(value) for key, value in LABELS.items()}
        self.names["genre"] = {}
        self.names["platform"] = {}
        with repository._connect() as db:
            meta = db.execute("SELECT value FROM metadata WHERE key='metadata'").fetchone()
            self.metadata = json.loads(meta[0]) if meta else {}
            # SQLite extracts just the small additional fields; payload_json is never retained.
            for r in db.execute("""SELECT id,type,titre_fr,titre_en,titre_original,annee,
                rang_popularite,note,votes,epoque,style_vestimentaire,ambiance_musicale,poster_url,
                json_extract(payload_json,'$.duree_minutes') AS runtime,
                json_extract(payload_json,'$.durees_episode_minutes') AS episodes,
                json_extract(payload_json,'$.langue_originale') AS language,
                json_extract(payload_json,'$.serie.statut') AS status FROM title ORDER BY rang_popularite,id"""):
                year = r["annee"]
                length = _duration(r["runtime"], json.loads(r["episodes"] or "[]"))
                self.rows.append({
                    "id": r["id"], "type": r["type"],
                    "titre": next((r[k].strip() for k in ("titre_fr", "titre_en", "titre_original") if r[k] and r[k].strip()), r["id"]),
                    "annee": year, "note": r["note"], "votes": r["votes"], "poster_url": r["poster_url"],
                    "duration_minutes": length, "duration": duration_bucket(length, r["type"]),
                    "language": r["language"], "status": STATUS.get(r["status"]),
                    "year": (str(year // 10 * 10) if year < 2020 else "2020") if year and year >= 1980 else "older" if year else None,
                    "era": r["epoque"], "clothing": r["style_vestimentaire"], "music": r["ambiance_musicale"],
                    "genre": set(), "platform": set(), "moment": set(),
                })
            by_id = {r["id"]: r for r in self.rows}
            for r in db.execute("SELECT title_id,genre_id,name FROM title_genre"):
                self.names["genre"][str(r["genre_id"])] = GENRE_NAMES.get(r["genre_id"], r["name"] or str(r["genre_id"]))
                by_id[r["title_id"]]["genre"].add(str(r["genre_id"]))
            for r in db.execute("SELECT title_id,provider_id,provider_name FROM title_provider WHERE country='FR' AND offer IN ('flatrate','free','ads')"):
                provider = PROVIDER_GROUPS.get(r["provider_id"], r["provider_id"])
                key = str(provider)
                self.names["platform"][key] = PROVIDER_NAMES.get(provider, (r["provider_name"] or key).strip())
                by_id[r["title_id"]]["platform"].add(key)
            for r in db.execute("SELECT title_id,moment FROM title_moment"):
                by_id[r["title_id"]]["moment"].add(r["moment"])
        self.by_id = {r["id"]: r for r in self.rows}
        self.allowed = {key: set(self.names.get(key, {})) for key, *_ in STEPS}
        for row in self.rows:
            for key in self.allowed:
                value = row.get(key)
                self.allowed[key].update(value if isinstance(value, set) else [value] if value is not None else [])
        self.allowed["rating"] = {"6", "7", "8", "9"}
        self.names["rating"] = {v: f"{v}/10 et plus" for v in self.allowed["rating"]}

    def steps(self, answers: dict) -> list:
        return [s for s in STEPS if s[0] != "status" or answers.get("type") == "serie"]

    def config(self) -> dict:
        return {"brand": BRAND, "version": 1, "steps": [{"key": k, "label": label} for k, label, *_ in STEPS],
                "catalogue_date": self.metadata.get("classement_du"), "total": len(self.rows), "country": "FR"}

    def label(self, key: str, value: str, kind: str | None = None) -> str:
        if key == "duration" and kind == "serie":
            return {"short": "30 min ou moins", "medium": "31 à 45 min", "long": "46 à 60 min", "epic": "Plus de 60 min"}[value]
        if key == "era" and value.startswith("annees_"):
            return "Années " + value[7:]
        return self.names.get(key, {}).get(value, value.upper() if key == "language" else value.replace("_", " ").capitalize())

    @staticmethod
    def matches(row: dict, key: str, values: list[str]) -> bool:
        if key == "rating":
            return row["note"] is not None and any(row["note"] >= int(v) for v in values)
        actual = row.get(key)
        return bool(actual.intersection(values)) if isinstance(actual, set) else actual in values

    def validate(self, state: dict) -> tuple[dict, list[str], list[str]]:
        if not isinstance(state, dict) or not isinstance(state.get("answers", {}), dict):
            raise ValueError("Parcours invalide. Recommence la sélection.")
        answers = state.get("answers", {})
        if set(answers) - self.allowed.keys():
            raise ValueError("Critère inconnu.")
        missing = False
        for key, *_ in self.steps(answers):
            if key not in answers:
                missing = True
                continue
            if missing:
                raise ValueError("Les étapes doivent suivre l’ordre du parcours.")
            value = answers[key]
            if value is None:
                if key in {"type", "genre"}:
                    raise ValueError("Le format et le genre sont nécessaires.")
                continue
            values = value if key == "platform" and isinstance(value, list) else [value]
            if not values or len(values) > 100 or any(not isinstance(v, str) or v not in self.allowed[key] for v in values):
                raise ValueError("Valeur de filtre invalide.")
        if "status" in answers and answers.get("type") != "serie":
            raise ValueError("Le statut concerne uniquement les séries.")
        branch, pending = state.get("branch", []), state.get("platforms", [])
        for values in (branch, pending):
            if not isinstance(values, list) or len(values) > 200 or any(not isinstance(v, str) for v in values) or len(set(values)) != len(values):
                raise ValueError("Branche invalide.")
        if any(v not in self.allowed["platform"] for v in pending):
            raise ValueError("Plateforme inconnue.")
        return answers, branch, pending

    def discover(self, state: dict) -> dict:
        answers, branch, pending = self.validate(state)
        steps = self.steps(answers)
        current = next((s for s in steps if s[0] not in answers), None)
        finished = state.get("finished", False)
        if not isinstance(finished, bool) or (finished and not answers.get("genre")):
            raise ValueError("Choisis d’abord un format et un genre.")
        key = current[0] if current else None
        if branch and (key is None or not set(branch) <= self.allowed[key]):
            raise ValueError("Cette branche n’est plus disponible.")
        if pending and key != "platform":
            raise ValueError("Sélection de plateformes hors étape.")
        rows = self.rows
        chips = []
        for step_key, title, *_ in steps:
            value = answers.get(step_key)
            if value is None:
                continue
            values = value if isinstance(value, list) else [value]
            rows = [r for r in rows if self.matches(r, step_key, values)]
            chips.append({"key": step_key, "label": title, "value": " · ".join(self.label(step_key, v, answers.get("type")) for v in values)})
        options = []
        preview = [r for r in rows if self.matches(r, "platform", pending)] if key == "platform" and pending else rows
        single_candidate = len(preview) == 1
        complete = not current or finished or single_candidate
        missing_duration = sum(r["duration"] is None for r in rows)
        if current and not complete:
            counts = Counter()
            for value in self.allowed[key]:
                count = sum(self.matches(row, key, [value]) for row in rows)
                if count:
                    counts[value] = count
            ordered = sorted(counts, key=lambda v: (-counts[v], self.label(key, v)))
            if key == "type":
                ordered = [v for v in ("film", "serie") if v in counts]
            elif key in {"year", "duration", "rating", "moment", "status"}:
                ordering = {"year": ["2020", "2010", "2000", "1990", "1980", "older"],
                            "duration": ["short", "medium", "long", "epic"],
                            "rating": ["6", "7", "8", "9"],
                            "moment": ["matin", "apres_midi", "soir", "nuit"],
                            "status": ["ended", "running", "canceled", "planned"]}[key]
                ordered = [v for v in ordering if v in counts]
            # Old saved binary branches are accepted, but no longer hide choices.
            if branch and not set(branch) <= set(ordered):
                raise ValueError("Cette branche n’est plus disponible.")
            if key == "platform":
                # Rank the pool before removing selected providers: never refill
                # the list with an eleventh provider after the first selection.
                ordered = [value for value in ordered[:10] if value not in pending]
            for rank, value in enumerate(ordered, start=1):
                compatible = [r for r in rows if self.matches(r, key, [value])]
                options.append({"label": self.label(key, value, answers.get("type")),
                                "values": [value], "count": len(compatible),
                                "featured": key == "genre" and rank <= 5,
                                "popularity_rank": rank if key in {"genre", "platform"} else None,
                                "subtitle": self._subtitle(key, value), "leaf": True,
                                "posters": [r["poster_url"] for r in compatible if r["poster_url"]][:3]})
        elif branch and not single_candidate:
            raise ValueError("Branche inattendue.")
        if pending:
            chips.append({"key": "platform", "label": "Plateformes", "value": " · ".join(self.label("platform", v) for v in pending)})
        return {"step": ({"key": key, "label": current[1], "title": current[2], "description": current[3],
                          "index": steps.index(current), "total": len(steps), "estimated": key in ESTIMATED,
                          "can_skip": key not in {"type", "genre"}, "missing_duration": missing_duration if key == "duration" else 0} if current and not complete else None),
                "options": options, "selection_mode": "final" if complete else "radial" if len(options) > 2 else "binary",
                "chips": chips, "total": len(preview),
                "results": [self.summary(r) for r in preview[:5]] if answers.get("genre") or single_candidate else [],
                "show_results": bool(answers.get("genre")) or single_candidate, "complete": complete,
                "final_result": self.summary(preview[0]) if single_candidate else None,
                "completion_reason": "single_candidate" if single_candidate else "finished" if complete else None,
                "platforms": [{"id": v, "name": self.label("platform", v)} for v in pending],
                "catalogue_date": self.metadata.get("classement_du")}

    @staticmethod
    def _subtitle(key: str, value: str) -> str:
        if key == "type":
            return "Toute une histoire, en une séance." if value == "film" else "Des personnages qu’on n’a pas envie de quitter."
        if key == "platform":
            return "Abonnement ou accès gratuit disponible en France."
        return "Choisir cette préférence"

    @staticmethod
    def summary(row: dict) -> dict:
        return {k: row[k] for k in ("id", "type", "titre", "annee", "note", "votes", "poster_url", "duration_minutes")}

    def detail(self, title_id: str) -> dict | None:
        item = self.repository.get_title(title_id)
        if item is None:
            return None
        row = self.by_id[title_id]
        offers = (item.get("plateformes_par_pays") or {}).get("FR", {})
        providers = {}
        for offer in ("flatrate", "free", "ads"):
            for provider in offers.get("offres", {}).get(offer, []):
                provider_id = PROVIDER_GROUPS.get(provider["id"], provider["id"])
                entry = providers.setdefault(str(provider_id), {"id": str(provider_id), "name": self.label("platform", str(provider_id)), "offers": []})
                label = {"flatrate": "Abonnement", "free": "Gratuit", "ads": "Gratuit avec publicité"}[offer]
                if label not in entry["offers"]:
                    entry["offers"].append(label)
        estimates = []
        for key, field in (("moment", "moments_conseilles"), ("era", "epoque_representee"), ("clothing", "esthetique_vestimentaire_suggeree"), ("music", "ambiance_musicale_suggeree")):
            value = item.get(field) or {}
            values = value.get("valeur", [])
            values = values if isinstance(values, list) else [values]
            estimates.append({"label": next(s[1] for s in STEPS if s[0] == key), "value": " · ".join(self.label(key, v) for v in values if isinstance(v, str)), "confidence": value.get("confiance", "inconnue")})
        return {**self.summary(row), "synopsis": next((item.get("synopsis", {}).get(k) for k in ("fr", "en", "original") if item.get("synopsis", {}).get(k)), "Synopsis indisponible."),
                "genres": [v["nom"] for v in item.get("genres", [])], "language": self.label("language", row["language"]) if row["language"] else None,
                "providers": list(providers.values()), "providers_date": offers.get("collecte_le"),
                "watch_url": offers.get("lien"), "trailer_url": (item.get("bande_annonce") or {}).get("url"), "estimates": estimates}
