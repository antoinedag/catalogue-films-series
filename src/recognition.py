"""Compatibility CLI for reco_image; inference is shared with Mauve."""
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plateforme.vision import image_recognizer, read_image


def identify_movie(query_image_path, top_k=10):
    return image_recognizer().identify(read_image(Path(query_image_path).read_bytes()), top_k)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Identifier une image parmi les quatre groupes indexés")
    parser.add_argument("image", type=Path)
    args = parser.parse_args()
    for result in identify_movie(args.image):
        print(f"Film : {result['movie']} | Similarité : {result['score']}")
