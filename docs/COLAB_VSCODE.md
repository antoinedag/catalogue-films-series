# Colab dans VS Code

## Connexion

1. Installer les extensions **Colab** de Google et **Jupyter** de Microsoft.
2. Ouvrir `notebooks/01_demarrage_catalogue.ipynb` depuis le dépôt cloné.
3. En haut à droite : **Select Kernel → Colab → Auto Connect**.
4. Se connecter avec son propre compte Google. Pour choisir une machine, utiliser **New Colab Server**. Le CPU suffit pour ce notebook.

Le notebook est enregistré dans la copie locale du dépôt, mais ses cellules s'exécutent sur le serveur Google. Ni les chemins Windows, ni `.venv`, ni le code local ne sont automatiquement disponibles sur ce serveur.

## Transférer uniquement le code nécessaire

Dans l'explorateur VS Code, sélectionner les dossiers `plateforme` et `scripts`, puis clic droit **Upload to Colab**. Vérifier leur présence dans `/content` via la vue Colab. Ne pas envoyer tout le dossier du projet : il contient potentiellement `.env`, `.venv` et les données lourdes.

Le notebook utilise ces dossiers sous `/content`. Si l'extension les place dans un sous-dossier, modifier `RACINE_PROJET` dans la cellule de paramètres.

## Accéder au catalogue

1. Ouvrir la [livraison Drive partagée](https://drive.google.com/drive/folders/1KlFOrEIeMe_ixCd7V11_Ep85r-ecK9FO), déjà accessible par lien. Le dossier parent n'est pas nécessaire.
2. Dans le Drive de chaque membre, ajouter un raccourci sous **Mon Drive** vers ce dossier partagé, nommé `catalogue_tmdb_20000_2026-09-27`.
3. Dans le notebook, mettre `UTILISER_DRIVE = True`, puis adapter `DOSSIER_LIVRAISON` si nécessaire.
4. Tout exécuter et autoriser le montage Drive. Le notebook restaure la base dans `/content/catalogue_tmdb`, puis l'ouvre en lecture seule.

Si vous disposez déjà d'une base complète dans le stockage Colab, mettre `UTILISER_DRIVE = False` et renseigner `BASE_CATALOGUE` directement. Pour monter Drive depuis l'extension : `Ctrl+Shift+P` → **Colab: Mount Google Drive to Server...**.

Les accès au notebook, au dépôt et à Drive sont distincts. Partager un notebook ne partage pas la machine d'exécution, ses variables ou ses bibliothèques. Chacun configure son environnement.

## Sauvegarder le travail

- Enregistrer le notebook local et pousser le code avec Git.
- Copier les résultats utiles sur Drive avant la fin de la session : `/content` est temporaire.
- Réinstaller les dépendances propres à une expérience dans une cellule de préparation.
- Ne pas modifier la base de référence ; produire les fichiers d'expérience dans un autre dossier.
- Un script lancé dans le terminal PowerShell local s'exécute toujours sur le PC. Pour lancer un script sur Colab, utiliser une cellule du notebook avec `%run /content/chemin/script.py`.

## Références officielles

- [Extension Google Colab](https://marketplace.visualstudio.com/items?itemName=google.colab)
- [Guide de connexion, upload et montage Drive](https://github.com/googlecolab/colab-vscode/wiki/User-Guide)
- [FAQ Colab et disponibilité des ressources](https://research.google.com/colaboratory/faq.html)
