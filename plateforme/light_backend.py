"""Run version_light's unedited sources behind Mauve's existing API.

Only integration concerns are overridden: model/index locations, the unused webcam
CLI import, read-only SQLite access and an extra result identifier for UI cards.
The original inference, facial preprocessing, SQL ranking and sampling run here.
Scoped imports never replace sys.modules or change the process working directory.
"""
from __future__ import annotations

import ast
import builtins
from functools import lru_cache
from pathlib import Path
import sqlite3
from types import ModuleType, SimpleNamespace

from .config import ROOT


class ModuleProxy:
    def __init__(self, module, **overrides):
        self.module = module
        self.overrides = overrides

    def __getattr__(self, name):
        return self.overrides[name] if name in self.overrides else getattr(self.module, name)


def load_source(name, imports=None, open_file=None):
    """Execute the exact source bytes, with file-local dependency bindings."""
    imports = imports or {}
    module = ModuleType("_mauve_light_" + name)
    path = ROOT / (name + ".py")
    module.__file__ = str(path)

    def scoped_import(name, globals=None, locals=None, fromlist=(), level=0):
        if not level and name in imports:
            return imports[name]
        return builtins.__import__(name, globals, locals, fromlist, level)

    module.__dict__["__builtins__"] = {
        **vars(builtins), "__import__": scoped_import,
        "open": open_file or builtins.open,
    }
    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    return module


@lru_cache(maxsize=1)
def mood_rules():
    tree = ast.parse((ROOT / "emotion_recommandation.py").read_bytes())
    return {target.id: ast.literal_eval(node.value)
            for node in tree.body if isinstance(node, ast.Assign)
            for target in node.targets if isinstance(target, ast.Name)
            and target.id in {"MOOD_GENRE_MAP", "MOOD_EXCLUDE_MAP"}}


@lru_cache(maxsize=1)
def load_emotion():
    import transformers
    from .vision import model_directory

    def pipeline(*args, **kwargs):
        local = model_directory() / "emotion"
        if all((local / name).is_file() for name in
               ("config.json", "preprocessor_config.json", "model.safetensors")):
            kwargs["model"] = str(local)
        return transformers.pipeline(*args, **kwargs)

    return load_source("emotion_record", {"transformers": ModuleProxy(transformers, pipeline=pipeline)})


@lru_cache(maxsize=4)
def load_recognizer(directory: Path):
    import numpy as np
    import open_clip
    from .vision import model_directory

    def local_path(path):
        path = Path(path)
        return directory / path.name if not path.is_absolute() else path

    def load(path, *args, **kwargs):
        return np.load(local_path(path), *args, **kwargs)

    def open_file(path, *args, **kwargs):
        return builtins.open(local_path(path), *args, **kwargs)

    def create_model(*args, **kwargs):
        weights = model_directory() / "clip/open_clip_model.safetensors"
        if weights.is_file() and kwargs.get("pretrained") == "laion2b_s34b_b79k":
            cfg = open_clip.get_pretrained_cfg("ViT-B-32", kwargs["pretrained"])
            kwargs.update(pretrained=str(weights), image_mean=cfg.get("mean"),
                          image_std=cfg.get("std"), image_interpolation=cfg.get("interpolation", "bicubic"),
                          image_resize_mode=cfg.get("resize_mode", "shortest"))
        return open_clip.create_model_and_transforms(*args, **kwargs)

    return load_source("recognition", {
        "numpy": ModuleProxy(np, load=load),
        "open_clip": ModuleProxy(open_clip, create_model_and_transforms=create_model),
    }, open_file)


def recommend_original(path: Path, emotion: str, limit: int, pool_size: int):
    """Original SQL, with the source's three CREATE INDEX statements disabled.

    All connections are read-only and closed even on SQL/pandas errors. Adding
    the selected id changes no filters, scores, ordering or random selection.
    """
    import pandas as pd
    connections = []

    def connect(_ignored):
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        connections.append(db)
        db.execute("PRAGMA query_only=ON")
        return db

    def read_sql(query, conn, **kwargs):
        marker = "s.titre_fr AS Titre,"
        if query.count(marker) != 1:
            raise RuntimeError("La requête version_light a changé : vérifier l'adaptateur des identifiants.")
        return pd.read_sql_query(query.replace(marker, "s.id AS _mauve_id, " + marker), conn, **kwargs)

    # The imported webcam CLI is not used by recommendation. Defer it so manual
    # mood still works without Torch/Transformers or a model download.
    webcam = SimpleNamespace(detecter_humeur_webcam=lambda *a, **kw: load_emotion().detecter_humeur_webcam(*a, **kw))
    source = load_source("emotion_recommandation", {"emotion_record": webcam})
    source.trouver_base_sqlite = lambda _ignored=None: str(path)
    source.preparer_index = lambda conn: None
    source.sqlite3 = SimpleNamespace(connect=connect)
    source.pd = ModuleProxy(pd, read_sql_query=read_sql)
    try:
        return source.recommander_films_fr(emotion, limite=limit, pool_candidats=pool_size)
    finally:
        for db in connections:
            db.close()
