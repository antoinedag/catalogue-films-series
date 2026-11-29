from collections import defaultdict
import cv2
from PIL import Image
from transformers import pipeline

# Charge le modèle Vision Transformer spécialisé dans la reconnaissance d'émotions faciales
emotion_classifier = pipeline(
    "image-classification", model="trpakov/vit-face-expression", device=-1
)

# Liste stricte des 4 émotions retenues pour le projet
EMOTIONS_CIBLES = {"happy", "sad", "angry", "neutral"}


def ameliorer_contraste(image_bgr):
  """Améliore la visibilité des traits (sourcils, plis) en faible luminosité via CLAHE."""
  lab = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2LAB)
  l, a, b = cv2.split(lab)
  clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
  l_eq = clahe.apply(l)
  return cv2.cvtColor(cv2.merge((l_eq, a, b)), cv2.COLOR_LAB2BGR)


def detecter_humeur_webcam(
    nb_captures: int = 15, facteur_neutral: float = 0.12
) -> str:
  """Détecte le visage, filtre les prédictions sur les 4 émotions cibles

  ('happy', 'sad', 'angry', 'neutral') et calibre 'neutral'.
  """
  face_cascade = cv2.CascadeClassifier(
      cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
  )
  cap = cv2.VideoCapture(0)

  if not cap.isOpened():
    raise RuntimeError("Impossible d'accéder à la webcam.")

  somme_scores = {emo: 0.0 for emo in EMOTIONS_CIBLES}
  captures_valides = 0

  print("Regarde la caméra... Analyse sur 4 émotions en cours.")

  while captures_valides < nb_captures:
    ret, frame = cap.read()
    if not ret:
      break

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    faces = face_cascade.detectMultiScale(
        gray, scaleFactor=1.1, minNeighbors=5, minSize=(60, 60)
    )

    if len(faces) > 0:
      # Sélectionne le visage principal (le plus grand)
      x, y, w, h = max(faces, key=lambda b: b[2] * b[3])

      # Marge de 25 % pour inclure les sourcils et le front
      marge_x, marge_y = int(w * 0.25), int(h * 0.25)
      x1 = max(0, x - marge_x)
      y1 = max(0, y - marge_y)
      x2 = min(frame.shape[1], x + w + marge_x)
      y2 = min(frame.shape[0], y + h + marge_y)

      # Découpe le visage et améliore le contraste
      face_crop = ameliorer_contraste(frame[y1:y2, x1:x2])
      pil_image = Image.fromarray(cv2.cvtColor(face_crop, cv2.COLOR_BGR2RGB))

      predictions = emotion_classifier(pil_image)

      # Conserve uniquement les scores des 4 émotions cibles
      scores_frame = {}
      for pred in predictions:
        label = pred["label"].lower()
        if label in EMOTIONS_CIBLES:
          score_pct = pred["score"] * 100.0
          somme_scores[label] += score_pct
          scores_frame[label] = (
              score_pct * facteur_neutral if label == "neutral" else score_pct
          )

      captures_valides += 1
      emo_instantanee = max(scores_frame, key=scores_frame.get)

      cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
      cv2.putText(
          frame,
          f"{emo_instantanee} ({captures_valides}/{nb_captures})",
          (x1, max(20, y1 - 10)),
          cv2.FONT_HERSHEY_SIMPLEX,
          0.8,
          (0, 255, 0),
          2,
      )

    cv2.imshow("Detection d'humeur (4 emotions)", frame)
    if cv2.waitKey(1) & 0xFF == ord("q"):
      break

  cap.release()
  cv2.destroyAllWindows()

  if captures_valides == 0:
    return "neutral"

  moyennes = {
      emo: val / captures_valides for emo, val in somme_scores.items()
  }
  moyennes_ajustees = {
      emo: (val * facteur_neutral if emo == "neutral" else val)
      for emo, val in moyennes.items()
  }

  print("\n--- Détail des scores moyens sur les 4 émotions (%) ---")
  for emo, val in sorted(moyennes.items(), key=lambda x: x[1], reverse=True):
    print(f"  {emo:<10} : {val:.1f}%")

  return max(moyennes_ajustees, key=moyennes_ajustees.get)
face_cascade = cv2.CascadeClassifier(
    cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
)


def analyser_frame_emotion(
    frame, somme_scores: dict, facteur_neutral: float = 0.12
):
    """Analyse une frame BGR, met à jour somme_scores en place et retourne l'émotion instantanée (ou None)."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    faces = face_cascade.detectMultiScale(
        gray, scaleFactor=1.1, minNeighbors=5, minSize=(60, 60)
    )
    if len(faces) == 0:
        return None

    x, y, w, h = max(faces, key=lambda b: b[2] * b[3])
    marge_x, marge_y = int(w * 0.25), int(h * 0.25)
    x1, y1 = max(0, x - marge_x), max(0, y - marge_y)
    x2, y2 = min(frame.shape[1], x + w + marge_x), min(frame.shape[0], y + h + marge_y)

    face_crop = ameliorer_contraste(frame[y1:y2, x1:x2])
    pil_image = Image.fromarray(cv2.cvtColor(face_crop, cv2.COLOR_BGR2RGB))
    predictions = emotion_classifier(pil_image)

    scores_frame = {}
    for pred in predictions:
        label = pred["label"].lower()
        if label in EMOTIONS_CIBLES:
            score_pct = pred["score"] * 100.0
            somme_scores[label] += score_pct
            scores_frame[label] = (
                score_pct * facteur_neutral if label == "neutral" else score_pct
            )

    return max(scores_frame, key=scores_frame.get)


if __name__ == "__main__":
  humeur = detecter_humeur_webcam(nb_captures=15, facteur_neutral=0.12)
  print(f"\nÉmotion retenue : {humeur}")