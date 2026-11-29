"""Bounded, isolated 15-frame scans using version_light's frame function."""
import secrets
import threading
import time


class EmotionScans:
    def __init__(self):
        self.lock = threading.Lock()
        self.scans = {}

    def analyze(self, image, detector, token=None, reset=False):
        if token is not None and (not isinstance(token, str) or len(token) != 32):
            raise ValueError("Identifiant de capture invalide.")
        if not isinstance(reset, bool):
            raise ValueError("reset doit être un booléen.")
        with self.lock:
            now = time.monotonic()
            self.scans = {key: value for key, value in self.scans.items() if now - value["updated"] < 180}
            if reset:
                self.scans.pop(token, None)
                token = None
            if token is None:
                if len(self.scans) >= 32:
                    raise ValueError("Trop de captures en cours. Réessaie dans quelques instants.")
                token = secrets.token_hex(16)
                self.scans[token] = {"scores": dict.fromkeys(("happy", "sad", "angry", "neutral"), 0.),
                                     "count": 0, "updated": now}
            if token not in self.scans:
                raise ValueError("Capture expirée ou terminée. Recommence avec reset: true.")
            scan = self.scans[token]
            # Commit scores/count only after successful inference.
            scores = dict(scan["scores"])
            try:
                emotion = detector.analyze_frame(image, scores, .12)
            except Exception:
                self.scans.pop(token, None)
                raise
            scan["updated"] = time.monotonic()
            result = {"session_id": token, "captures_valides": scan["count"], "cible": 15}
            if emotion is None:
                return {**result, "status": "no_face"}
            scan["scores"] = scores
            scan["count"] += 1
            result["captures_valides"] = scan["count"]
            if scan["count"] < 15:
                return {**result, "status": "collecting", "emo_instantanee": emotion}
            means = {key: (value / scan["count"]) * (.12 if key == "neutral" else 1)
                     for key, value in scores.items()}
            self.scans.pop(token)
            return {**result, "status": "done", "emotion": max(means, key=means.get)}
