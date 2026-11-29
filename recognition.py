from collections import defaultdict
import json
import faiss
import numpy as np
import open_clip
from PIL import Image
import torch

device = "cuda" if torch.cuda.is_available() else "cpu"
model, _, preprocess = open_clip.create_model_and_transforms(
    "ViT-B-32", pretrained="laion2b_s34b_b79k"
)
model = model.to(device).eval()

# Chargés une seule fois à l'import du module
embeddings = np.load("embeddings/embeddings.npy").astype("float32")
with open("embeddings/metadata.json", "r", encoding="utf-8") as f:
    metadata = json.load(f)

index = faiss.IndexFlatIP(embeddings.shape[1])
index.add(embeddings)


def identify_movie(image_input, top_k: int = 10):
    """Accepte aussi bien un chemin (str) qu'une image PIL déjà ouverte."""
    image = (
        Image.open(image_input).convert("RGB")
        if isinstance(image_input, str)
        else image_input.convert("RGB")
    )
    image_tensor = preprocess(image).unsqueeze(0).to(device)

    with torch.no_grad():
        query_embedding = model.encode_image(image_tensor)
        query_embedding /= query_embedding.norm(dim=-1, keepdim=True)
        query_embedding = query_embedding.cpu().numpy().astype("float32")

    distances, indices = index.search(query_embedding, min(top_k, len(metadata)))

    movie_scores = defaultdict(list)
    for i in range(len(indices[0])):
        idx = indices[0][i]
        score = float(distances[0][i])
        movie_name = metadata[idx]["movie"]
        movie_scores[movie_name].append(score)

    final_results = []
    for movie, scores in movie_scores.items():
        avg_score = sum(scores) / len(scores)
        max_score = max(scores)
        final_score = (max_score * 0.7) + (avg_score * 0.3)
        final_results.append({"movie": movie, "score": round(final_score, 3)})

    final_results.sort(key=lambda x: x["score"], reverse=True)
    return final_results