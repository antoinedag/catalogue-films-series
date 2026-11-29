import base64
import io
import cv2
import numpy as np
from fastapi import FastAPI, File, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel

# Appels directs à tes 3 modules
from emotion_recommandation import recommander_films_fr
from emotion_record import EMOTIONS_CIBLES, analyser_frame_emotion
from recognition import identify_movie

app = FastAPI(title="Ciné-IA")

NB_CAPTURES_CIBLE = 15
FACTEUR_NEUTRAL = 0.12
session_emotion = {
    "somme_scores": {emo: 0.0 for emo in EMOTIONS_CIBLES},
    "captures_valides": 0,
}


class FramePayload(BaseModel):
    image_base64: str
    reset: bool = False


@app.post("/api/identify-image")
async def api_identify_image(file: UploadFile = File(...)):
    image = Image.open(io.BytesIO(await file.read()))
    return {"results": identify_movie(image)[:5]}


@app.post("/api/analyze-frame")
async def api_analyze_frame(payload: FramePayload):
    if payload.reset:
        session_emotion["somme_scores"] = {emo: 0.0 for emo in EMOTIONS_CIBLES}
        session_emotion["captures_valides"] = 0

    encoded = payload.image_base64.split(",", 1)[-1]
    frame = cv2.imdecode(
        np.frombuffer(base64.b64decode(encoded), np.uint8), cv2.IMREAD_COLOR
    )

    emo_instantanee = analyser_frame_emotion(
        frame, session_emotion["somme_scores"], FACTEUR_NEUTRAL
    )
    if emo_instantanee is None:
        return {
            "status": "no_face",
            "captures_valides": session_emotion["captures_valides"],
            "cible": NB_CAPTURES_CIBLE,
        }

    session_emotion["captures_valides"] += 1
    count = session_emotion["captures_valides"]

    if count < NB_CAPTURES_CIBLE:
        return {
            "status": "collecting",
            "captures_valides": count,
            "cible": NB_CAPTURES_CIBLE,
            "emo_instantanee": emo_instantanee,
        }

    moyennes = {
        emo: (val / count) * FACTEUR_NEUTRAL if emo == "neutral" else (val / count)
        for emo, val in session_emotion["somme_scores"].items()
    }
    emotion_finale = max(moyennes, key=moyennes.get)
    films = recommander_films_fr(emotion=emotion_finale, limite=10, pool_candidats=50)

    return {
        "status": "done",
        "emotion": emotion_finale,
        "films": films.fillna("").to_dict(orient="records"),
    }


@app.get("/api/recommend-by-mood/{emotion}")
async def api_recommend_manual(emotion: str):
    films = recommander_films_fr(emotion=emotion, limite=10, pool_candidats=50)
    return {"emotion": emotion, "films": films.fillna("").to_dict(orient="records")}


app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/")
async def root():
    return FileResponse("static/index.html")