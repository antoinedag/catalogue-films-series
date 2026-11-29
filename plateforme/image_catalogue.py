"""Resolve image-index labels without silently choosing between homonyms."""
import unicodedata
from collections import defaultdict


def plain(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if c.isalnum())


class ImageCatalogue:
    def __init__(self, discovery):
        self.discovery = discovery
        self.by_id = {row["id"]: row for row in discovery.rows}
        self.lookup = defaultdict(set)
        with discovery.repository._connect() as db:
            for row in db.execute("SELECT id,titre_fr,titre_en,titre_original FROM title"):
                for name in row[1:]:
                    if name:
                        self.lookup[plain(name)].add(row[0])

    def resolve(self, matches):
        output = []
        for match in matches:
            ids = self.lookup.get(plain(match["movie"]), set())
            items = [self.discovery.summary(self.by_id[key]) for key in sorted(ids)]
            output.append({**match, "items": items, "ambiguous": len(items) > 1,
                           "notice": "Plusieurs œuvres correspondent : choisis la bonne version." if len(items) > 1 else
                           "Ce groupe d’images n’est pas associé à une fiche exacte du catalogue." if not items else None})
        return {"matches": output,
                "notice": "Recherche limitée à Dragon Ball, Dune, Inception et Interstellar. Le score de similarité n’est pas une probabilité d’identification."}
