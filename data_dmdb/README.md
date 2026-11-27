# Données du catalogue TMDB

Les morceaux d'archives sont rangés par format dans `json/` et `sqlite/`. `manifest.json` contient les tailles et empreintes SHA-256 attendues.

Ces données sont locales et exclues de Git pour éviter d'alourdir les commits. Pour reconstruire chaque archive gzip, concaténer ses morceaux dans l'ordre `part001`, `part002`, etc. (PowerShell : `Get-Content -AsByteStream` n'est pas adapté aux gros binaires ; utiliser `cmd /c copy /b ...`). L'archive SQLite décompressée occupe environ 1,56 Go.
