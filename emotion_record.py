"""Compatibility webcam CLI with a time limit and unconditional cleanup."""
import time
from collections import defaultdict
from plateforme.vision import emotion_detector

EMOTIONS_CIBLES = {"happy", "sad", "angry", "neutral"}


def detecter_humeur_webcam(nb_captures=15, facteur_neutral=.12, timeout=30):
    import cv2
    from PIL import Image
    if isinstance(nb_captures, bool) or not isinstance(nb_captures, int) or not 1 <= nb_captures <= 60:
        raise ValueError("Choisis entre 1 et 60 captures.")
    if not 0 < facteur_neutral <= 1 or not 0 < timeout <= 120:
        raise ValueError("Facteur neutral ou délai invalide.")
    cap = cv2.VideoCapture(0)
    scores = defaultdict(float)
    captures = 0
    deadline = time.monotonic() + timeout
    try:
        if not cap.isOpened():
            raise RuntimeError("Impossible d’accéder à la webcam.")
        while captures < nb_captures and time.monotonic() < deadline:
            ret, frame = cap.read()
            if not ret:
                break
            cv2.imshow("Expression — q pour quitter", frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
            try:
                result = emotion_detector().detect(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)), facteur_neutral)
            except ValueError:
                continue
            for key, value in result["scores"].items():
                scores[key] += value
            captures += 1
    finally:
        cap.release()
        cv2.destroyAllWindows()
    if not captures:
        raise ValueError("Aucun visage analysé avant la fin de la capture.")
    return max(scores, key=lambda key: scores[key] * (facteur_neutral if key == "neutral" else 1))


if __name__ == "__main__":
    print("Expression estimée :", detecter_humeur_webcam())
