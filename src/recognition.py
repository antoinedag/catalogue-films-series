import numpy as np
import json
import torch
import open_clip
import faiss
from PIL import Image
from collections import defaultdict

device = "cuda" if torch.cuda.is_available() else "cpu"
model, _, preprocess = open_clip.create_model_and_transforms('ViT-B-32', pretrained='laion2b_s34b_b79k')
model = model.to(device)
model.eval()

def identify_movie(query_image_path, top_k=10):
    embeddings = np.load("embeddings/embeddings.npy").astype('float32')
    with open("embeddings/metadata.json", "r", encoding="utf-8") as f:
        metadata = json.load(f)
        
    index = faiss.IndexFlatIP(embeddings.shape[1])
    index.add(embeddings)
    
    image = Image.open(query_image_path).convert('RGB')
    image_tensor = preprocess(image).unsqueeze(0).to(device)
    
    with torch.no_grad():
        query_embedding = model.encode_image(image_tensor)
        query_embedding /= query_embedding.norm(dim=-1, keepdim=True)
        query_embedding = query_embedding.cpu().numpy().astype('float32')
        
    distances, indices = index.search(query_embedding, min(top_k, len(metadata)))
    
    # Agréger les scores par film (moyenne des meilleures correspondances)
    movie_scores = defaultdict(list)
    for i in range(len(indices[0])):
        idx = indices[0][i]
        score = float(distances[0][i])
        movie_name = metadata[idx]['movie']
        movie_scores[movie_name].append(score)
        
    # Calculer le score final par film (ex: score max ou moyenne)
    final_results = []
    for movie, scores in movie_scores.items():
        avg_score = sum(scores) / len(scores)
        max_score = max(scores)
        # Combinaison du meilleur match et de la moyenne
        final_score = (max_score * 0.7) + (avg_score * 0.3)
        final_results.append({"movie": movie, "score": round(final_score, 3)})
        
    # Trier par score décroissant
    final_results.sort(key=lambda x: x['score'], reverse=True)
    return final_results

if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        results = identify_movie(sys.argv[1])
        print("\n--- IDENTIFICATION DU FILM ---")
        for res in results:
            print(f"Film : {res['movie']} | Score : {res['score']}")