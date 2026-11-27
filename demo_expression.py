from __future__ import annotations

from functools import lru_cache

import cv2
import numpy as np
import pandas as pd
import streamlit as st
import torch
from PIL import Image
from transformers import pipeline

from plateforme import CatalogueRepository


MODEL_ID = "trpakov/vit-face-expression"
MODEL_REVISION = "ef0bc6f"
MIN_CONFIDENCE = 0.40

# Mapping de démonstration à faire confirmer par l'utilisateur.
# Les identifiants sont ceux des genres TMDB.
GENRES_PAR_EXPRESSION: dict[str, list[int]] = {
    "happy": [35, 12, 16],       # comédie, aventure, animation
    "sad": [35, 10751, 12],      # comédie, famille, aventure
    "angry": [28, 12],           # action, aventure
    "fear": [35, 10751, 12],     # comédie, famille, aventure
    "disgust": [12, 16],         # aventure, animation
    "surprise": [9648, 12],      # mystère, aventure
    "neutral": [],               # exploration populaire sans filtre de genre
}

NOMS_FR = {
    "angry": "expression classée comme colère",
    "disgust": "expression classée comme dégoût",
    "fear": "expression classée comme peur",
    "happy": "expression classée comme joie",
    "neutral": "expression classée comme neutre",
    "sad": "expression classée comme tristesse",
    "surprise": "expression classée comme surprise",
    "uncertain": "expression indéterminée",
}


@lru_cache(maxsize=1)
def get_classifier():
    """Charge le modèle une fois, puis le garde en mémoire pour les analyses."""
    return pipeline(
        "image-classification",
        model=MODEL_ID,
        revision=MODEL_REVISION,
        device=0 if torch.cuda.is_available() else -1,
        model_kwargs={"use_safetensors": True},
    )


def crop_largest_face(image: Image.Image) -> Image.Image:
    rgb = np.asarray(image.convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    detector = cv2.CascadeClassifier(cascade_path)
    if detector.empty():
        raise RuntimeError("Le détecteur de visage OpenCV n'a pas pu être chargé.")

    faces = detector.detectMultiScale(
        cv2.equalizeHist(gray), scaleFactor=1.1, minNeighbors=5, minSize=(80, 80)
    )
    if len(faces) == 0:
        raise ValueError("Aucun visage détecté. Essaie avec un visage bien éclairé et de face.")

    x, y, width, height = max(faces, key=lambda rect: rect[2] * rect[3])
    pad_x, pad_y = int(width * 0.18), int(height * 0.18)
    left, top = max(0, x - pad_x), max(0, y - pad_y)
    right, bottom = min(rgb.shape[1], x + width + pad_x), min(rgb.shape[0], y + height + pad_y)
    return Image.fromarray(rgb[top:bottom, left:right])


def analyze_expression(image: Image.Image) -> tuple[str, pd.DataFrame, Image.Image]:
    face = crop_largest_face(image)
    raw_predictions = get_classifier()(face, top_k=None)
    probabilities = pd.DataFrame(raw_predictions).rename(
        columns={"label": "expression", "score": "probabilite"}
    )
    probabilities = probabilities.sort_values("probabilite", ascending=False).reset_index(drop=True)
    top = probabilities.iloc[0]
    label = str(top["expression"]).lower()
    if float(top["probabilite"]) < MIN_CONFIDENCE:
        label = "uncertain"
    return label, probabilities, face


@lru_cache(maxsize=1)
def get_catalogue() -> CatalogueRepository:
    return CatalogueRepository()


def recommend(style: str, kind: str, limit: int = 8) -> list[dict]:
    repository = get_catalogue()
    genre_ids = GENRES_PAR_EXPRESSION.get(style, [])
    candidate_rows: list[dict] = []

    # Sans genre associé (expression neutre ou ambiguë), on propose une sélection
    # de découverte. Les doublons venant de plusieurs genres sont ensuite regroupés.
    pages = [repository.list_titles(type=kind, limit=40)] if not genre_ids else [
        repository.list_titles(type=kind, genre_id=genre_id, limit=40)
        for genre_id in genre_ids
    ]
    for page in pages:
        for position, item in enumerate(page["items"], start=1):
            candidate_rows.append({
                **item,
                "score_demo": 1 / position,
            })

    if not candidate_rows:
        return []
    frame = pd.DataFrame(candidate_rows)
    grouped = frame.groupby("id", as_index=False).agg(
        titre=("titre", "first"),
        type=("type", "first"),
        annee=("annee", "first"),
        note=("note", "first"),
        votes=("votes", "first"),
        poster_url=("poster_url", "first"),
        score_demo=("score_demo", "sum"),
    )
    grouped = grouped.sort_values(
        ["score_demo", "votes", "titre"],
        ascending=[False, False, True],
        na_position="last",
    )
    return grouped.head(limit).drop(columns="score_demo").to_dict(orient="records")


st.set_page_config(page_title="Démo cinéma et expressions", page_icon="🎬", layout="centered")
st.markdown(
    """
    <style>
      .assistant-bubble {
        position: fixed; right: 22px; bottom: 22px; z-index: 999;
        width: 245px; padding: 14px 16px; border-radius: 18px 18px 4px 18px;
        color: #fff; background: #252b4a; box-shadow: 0 8px 28px #0003;
        font: 14px/1.45 sans-serif;
      }
      .assistant-bubble strong { display: block; margin-bottom: 4px; }
      .poster { width: 52px; border-radius: 7px; }
    </style>
    <aside class="assistant-bubble">
      <strong>🎬 Assistant cinéma</strong>
      Je peux proposer une ambiance à partir d’une expression visible. Tu gardes le choix.
    </aside>
    """,
    unsafe_allow_html=True,
)

st.title("Démo de suggestions cinéma")
st.write(
    "Prends une photo seulement si tu le souhaites. L’image est analysée par ce serveur local "
    "et n’est pas enregistrée par cette démo. Le modèle classe une expression visible ; "
    "il ne peut pas déterminer avec certitude ce que tu ressens."
)

source = st.radio("Comment veux-tu choisir ?", ["Choisir une ambiance", "Prendre une photo"], horizontal=True)
kind = st.selectbox("Type de catalogue", ["film", "serie"], format_func=lambda value: "Film" if value == "film" else "Série")
style = "neutral"
probabilities = None

if source == "Choisir une ambiance":
    style_options = {
        "Découverte (sans filtre de genre)": "neutral",
        "Quelque chose de léger": "happy",
        "Quelque chose de réconfortant": "sad",
        "Quelque chose de dynamique": "angry",
        "Quelque chose d’aventureux": "surprise",
    }
    selected = st.selectbox("Quelle ambiance te tente ?", list(style_options))
    style = style_options[selected]
else:
    photo = st.camera_input("Autoriser la caméra et prendre une photo")
    if photo is not None and st.button("Analyser cette photo", type="primary"):
        try:
            image = Image.open(photo).convert("RGB")
            with st.spinner("Analyse locale en cours…"):
                style, probabilities, face = analyze_expression(image)
            st.session_state["expression_style"] = style
            st.session_state["expression_probabilities"] = probabilities
            st.session_state["face_preview"] = face
        except (ValueError, RuntimeError) as error:
            st.error(str(error))
        except Exception as error:
            st.error(f"Le modèle n’a pas pu démarrer : {error}")

    style = st.session_state.get("expression_style", "neutral")
    probabilities = st.session_state.get("expression_probabilities")
    if probabilities is not None:
        st.image(st.session_state["face_preview"], caption="Recadrage analysé localement", width=220)
        top = probabilities.iloc[0]
        st.info(
            f"Le modèle propose : **{NOMS_FR.get(style, style)}** "
            f"({top['probabilite']:.0%} sur cette image). Ce score n’est pas une certitude."
        )
        st.dataframe(
            probabilities.assign(probabilite=probabilities["probabilite"].map(lambda value: f"{value:.1%}")),
            hide_index=True,
            use_container_width=True,
        )
        if st.button("Utiliser cette piste", type="primary"):
            st.session_state["confirmed_style"] = style
    else:
        st.caption("Tu peux aussi choisir une ambiance manuellement dans le sélecteur ci-dessous.")
        manual_options = {
            "Découverte (sans filtre de genre)": "neutral",
            "Quelque chose de léger": "happy",
            "Quelque chose de réconfortant": "sad",
            "Quelque chose de dynamique": "angry",
            "Quelque chose d’aventureux": "surprise",
        }
        style = manual_options[st.selectbox("Choisir manuellement", list(manual_options), key="manual_style")]
        st.session_state["confirmed_style"] = style

if source == "Choisir une ambiance":
    st.session_state["confirmed_style"] = style

if st.button("Afficher les suggestions"):
    confirmed = st.session_state.get("confirmed_style", "neutral")
    try:
        items = recommend(confirmed, kind)
        if not items:
            st.warning("Aucun titre trouvé avec ce filtre dans le catalogue.")
        else:
            st.subheader("Suggestions du catalogue")
            for item in items:
                rating = f" · note {item['note']:.1f}/10" if item.get("note") is not None else ""
                year = f" · {item['annee']}" if item.get("annee") else ""
                st.markdown(f"**{item['titre']}**{year}{rating}")
    except FileNotFoundError:
        st.warning(
            "La base finale du catalogue est absente. Génère d’abord le catalogue TMDB "
            "avec les commandes du README_TMDB.md, puis relance cette démo."
        )
    except Exception as error:
        st.error(f"Impossible de consulter le catalogue : {error}")

st.caption(
    "Démo pédagogique : les étiquettes d’expressions et leur association aux genres sont "
    "des approximations. Elles ne doivent pas être utilisées pour déduire l’état émotionnel d’une personne."
)
