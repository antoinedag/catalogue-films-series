"""Explainable content recommendations; no catalogue writes or external API."""
from __future__ import annotations

import difflib
import math
import unicodedata
from collections import Counter

from .discovery import DiscoveryService

WEIGHTS = {"genre": .45, "keyword": .35, "director": .10, "cast": .10}
METHODS = {"baseline", "weighted_rating", "genre", "content", "popularity"}


def normalize(vector: dict[str, float]) -> dict[str, float]:
    norm = math.sqrt(sum(v * v for v in vector.values()))
    return {key: value / norm for key, value in vector.items()} if norm else {}


def dot(left: dict, right: dict) -> float:
    if len(left) > len(right):
        left, right = right, left
    return sum(value * right.get(key, 0.) for key, value in left.items())


def jaccard(left: set, right: set) -> float:
    return len(left & right) / len(left | right) if left or right else 0.


class RecommendationEngine:
    def __init__(self, discovery: DiscoveryService):
        self.discovery = discovery
        self.films = {row["id"]: row for row in discovery.rows if row["type"] == "film"}
        self.features = {key: {"genre": set(row["genre"]), "keyword": set(), "director": set(), "cast": set()} for key, row in self.films.items()}
        self.names = {"genre:" + key: value for key, value in discovery.names["genre"].items()}
        with discovery.repository._connect() as db:
            for row in db.execute("SELECT k.title_id,k.keyword_id,k.name FROM title_keyword k JOIN title t ON t.id=k.title_id WHERE t.type='film'"):
                key = str(row["keyword_id"])
                self.features[row["title_id"]]["keyword"].add(key)
                self.names["keyword:" + key] = row["name"] or key
            for row in db.execute("SELECT p.title_id,p.person_id,p.name FROM title_person p JOIN title t ON t.id=p.title_id WHERE t.type='film' AND p.role='Director'"):
                key = str(row["person_id"])
                self.features[row["title_id"]]["director"].add(key)
                self.names["director:" + key] = row["name"] or key
            # Preserve credit order; only the first ten cast members, not every extra.
            for row in db.execute("""SELECT t.id,json_extract(p.value,'$.id') AS person_id,
                json_extract(p.value,'$.nom') AS name FROM title t,
                json_each(t.payload_json,'$.distribution') p
                WHERE t.type='film' AND CAST(p.key AS INTEGER)<10"""):
                if row["person_id"] is not None:
                    key = str(row["person_id"])
                    self.features[row["id"]]["cast"].add(key)
                    self.names["cast:" + key] = row["name"] or key
        frequencies = Counter(f"{block}:{value}" for features in self.features.values() for block, values in features.items() for value in values)
        count = len(self.films)
        self.idf = {key: math.log((1 + count) / (1 + frequency)) + 1 for key, frequency in frequencies.items()}
        self.vectors = {}
        for key, features in self.features.items():
            combined = {}
            for block, values in features.items():
                block_vector = normalize({f"{block}:{value}": self.idf[f"{block}:{value}"] if block != "genre" else 1. for value in values})
                combined.update({token: value * math.sqrt(WEIGHTS[block]) for token, value in block_vector.items()})
            self.vectors[key] = normalize(combined)
        ratings = [r["note"] for r in self.films.values() if r["note"] is not None and (r["votes"] or 0) >= 100]
        self.mean_rating = sum(ratings) / len(ratings) if ratings else 5.
        self.search_names = {self._plain(row["titre"]): key for key, row in self.films.items()}

    @staticmethod
    def _plain(text: str) -> str:
        return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))

    def search(self, query: str) -> dict:
        if not isinstance(query, str) or len(query) > 120:
            raise ValueError("La recherche doit contenir au maximum 120 caractères.")
        if len(query.strip()) < 2:
            return {"items": [], "approximate": False}
        page = self.discovery.repository.search_titles(query, type="film", limit=8)
        if page["items"]:
            return {"items": page["items"], "approximate": False}
        names = difflib.get_close_matches(self._plain(query.strip()), self.search_names, n=8, cutoff=.6)
        # Expand homonyms instead of silently selecting a single film by its title.
        matches = {name for name in names}
        rows = [r for r in self.films.values() if self._plain(r["titre"]) in matches]
        rows.sort(key=lambda r: (-difflib.SequenceMatcher(None, self._plain(query), self._plain(r["titre"])).ratio(), r["id"]))
        return {"items": [self.discovery.summary(r) for r in rows[:8]], "approximate": bool(rows)}

    def quality(self, row: dict, prior_votes: int = 500) -> float:
        votes = row["votes"] or 0
        return (votes * (row["note"] if row["note"] is not None else self.mean_rating) + prior_votes * self.mean_rating) / (votes + prior_votes) / 10

    def profile(self, title_ids: list[str]) -> dict[str, float]:
        profile = Counter()
        for key in title_ids:
            for token, value in self.vectors[key].items():
                profile[token] += value / len(title_ids)
        return normalize(dict(profile))

    def detail_sections(self, title_id: str, limit: int = 20) -> dict[str, list[dict]]:
        """Recommandations à afficher sous la fiche d'un film ou d'une série."""
        current = self.discovery.by_id.get(title_id)
        if current is None:
            return {}

        def summaries(rows):
            return [
                self.discovery.summary(row)
                for row in rows
                if row["id"] != title_id
            ][:limit]

        sections = {
            "era": [],
            "music": [],
            "clothing": [],
            "time": [],
            "actors": [],
            "producer": [],
            "similar": [],
        }

        # Les quatre critères estimés sont déjà présents dans l'index du catalogue.
        for key in ("era", "music", "clothing", "moment"):
            value = current.get(key)
            if value:
                matches = [
                    row for row in self.discovery.rows
                    if row["id"] != title_id
                    and row["type"] == current["type"]
                    and row.get(key) == value
                ]
                sections[{
                    "era": "era",
                    "music": "music",
                    "clothing": "clothing",
                    "moment": "time",
                }[key]] = summaries(matches)

        # Similarité de contenu existante : moteur limité aux films.
        if title_id in self.films:
            sections["similar"] = self.recommend(
                [title_id], limit=limit, min_votes=0
            )["items"]

            # Acteurs et réalisateurs communs à partir des caractéristiques indexées.
            current_features = self.features[title_id]
            for key in ("cast", "director"):
                shared = current_features[key]
                if not shared:
                    continue

                matches = [
                    row for film_id, row in self.films.items()
                    if film_id != title_id
                    and shared.intersection(self.features[film_id][key])
                ]
                matches.sort(key=lambda row: (
                    -len(shared.intersection(self.features[row["id"]][key])),
                    -(row["votes"] or 0),
                    row["id"],
                ))

                if key == "cast":
                    sections["actors"] = summaries(matches)

        return sections

    def recommend(self, title_ids: list[str], *, limit: int = 5, min_votes: int = 100,
                  method: str = "content", diversify: bool = True) -> dict:
        if not isinstance(title_ids, list) or not 1 <= len(title_ids) <= 3 or any(not isinstance(key, str) or key not in self.films for key in title_ids):
            raise ValueError("Choisis entre un et trois films présents dans le catalogue.")
        if len(set(title_ids)) != len(title_ids):
            raise ValueError("Choisis des films différents.")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 20:
            raise ValueError("Le nombre de propositions doit être compris entre 1 et 20.")
        if isinstance(min_votes, bool) or not isinstance(min_votes, int) or not 0 <= min_votes <= 1000000:
            raise ValueError("Le seuil de votes est invalide.")
        if not isinstance(method, str) or method not in METHODS or not isinstance(diversify, bool):
            raise ValueError("Méthode de recommandation invalide.")
        if method == "baseline" and len(title_ids) != 1:
            raise ValueError("La méthode du sujet utilise un seul film de référence.")
        genres = set().union(*(self.films[key]["genre"] for key in title_ids))
        profile = self.profile(title_ids)
        ranked = []
        for key, row in self.films.items():
            if key in title_ids or row["note"] is None or (row["votes"] or 0) < min_votes or not row["genre"] & genres:
                continue
            similarity = max(0., min(1., dot(profile, self.vectors[key])))
            quality = self.quality(row)
            genre_similarity = sum(jaccard(row["genre"], self.films[seed]["genre"]) for seed in title_ids) / len(title_ids)
            score = {"baseline": row["note"] / 10, "weighted_rating": quality,
                     "genre": genre_similarity, "content": .9 * similarity + .1 * quality,
                     "popularity": 0.}[method]
            ranked.append({"id": key, "score": score, "similarity": similarity,
                           "quality": quality, "genre_similarity": genre_similarity})
        # Dict insertion order is already popularity rank then id, but explicit ranks
        # make the comparator independent of the caller's dictionary implementation.
        if method == "popularity":
            ranks = {key: i for i, key in enumerate(self.films)}
            ranked.sort(key=lambda r: ranks[r["id"]])
        else:
            ranked.sort(key=lambda r: (-r["score"], -(self.films[r["id"]]["votes"] or 0), r["id"]))
        selected = []
        if method == "content" and diversify:
            pool = ranked[:100]
            while pool and len(selected) < limit:
                def rerank(candidate):
                    redundancy = max((dot(self.vectors[candidate["id"]], self.vectors[pick["id"]]) for pick in selected), default=0.)
                    return .85 * candidate["score"] - .15 * redundancy
                best = max(pool, key=rerank)
                selected.append(best)
                pool.remove(best)
        else:
            selected = ranked[:limit]
        items = []
        for candidate in selected:
            key = candidate["id"]
            contributions = sorted(((profile[token] * value, token) for token, value in self.vectors[key].items() if token in profile), reverse=True)
            reasons = []
            for block, label in (("keyword", "Thèmes communs"), ("genre", "Genres communs"), ("director", "Même réalisation"), ("cast", "Acteurs en commun")):
                names = [self.names.get(token, token.split(":", 1)[1]) for _, token in contributions if token.startswith(block + ":")][:3]
                if names:
                    reasons.append(label + " : " + ", ".join(names))
            sources = [{"id": seed, "titre": self.films[seed]["titre"], "similarity": round(dot(self.vectors[seed], self.vectors[key]), 6)} for seed in title_ids]
            items.append({**self.discovery.summary(self.films[key]),
                          **{name: round(candidate[name], 6) for name in ("score", "similarity", "quality", "genre_similarity")},
                          "reasons": reasons[:3], "sources": sources})
        return {"items": items, "seeds": [self.discovery.summary(self.films[key]) for key in title_ids],
                "method": method, "limit": limit, "min_votes": min_votes, "eligible_count": len(ranked),
                "diversified": method == "content" and diversify,
                "catalogue_date": self.discovery.metadata.get("classement_du"),
                "notice": "Moins de films compatibles que demandé." if len(items) < limit else None}
