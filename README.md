# Publication automatique des reels Royal Milo

Dépôt **privé**. Le PC fabrique les reels (tâche Claude de 14h), puis
`Reels\_outils\planifier_cloud.py` dépose chaque vidéo + couverture dans une **Release** et ajoute
le créneau à `planning.json`.

À chaque créneau (07:30, 09:00, 11:00, 12:00, 13:30, 16:00, 17:30, 18:30, 19:30, 21:00, heure de
Paris), GitHub Actions (`.github/workflows/publier.yml`) lance `publier_du.py`, qui publie les 4 :

- reel Instagram (avec couverture) ;
- reel Facebook (Page Royal Milo, avec miniature) ;
- story Instagram ;
- story Facebook.

Le résultat est écrit dans `planning.json` (statut `PUBLIÉ` / `ÉCHEC`) et la Release (les vidéos) est
supprimée. GitHub peut démarrer avec 5 à 15 min de retard.

La clé Meta est le secret `META_TOKEN` du dépôt (jamais dans les fichiers).
