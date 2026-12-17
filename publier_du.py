"""Exécuté par GitHub Actions : publie les reels dont l'heure est arrivée.
Même fichier dans les 3 dépôts : royal-milo-publication, eclosia-publication, dix-comptes-publication.

planning.json = liste d'éléments :
  {"tag": "reel-20261115-1200", "heure": "2026-11-15T12:00:00+01:00", "nom": "...",
   "legende": "...", "video": "reel.mp4", "couverture": "couverture.jpg",
   "test": false, "statut": "EN ATTENTE", "resultat": {}}
  (10 comptes : en plus "compte": "argent-malin", ...)

Pour chaque élément EN ATTENTE dont l'heure est passée (et pas de plus de 12 h) :
télécharge les fichiers de la Release <tag>, publie les 4 (reel + story Instagram, reel + story
Facebook) avec meta_api.py, note le résultat, puis supprime la Release (les vidéos).
Un élément « test » vérifie la chaîne sans rien publier.
« seulement » : ["reel_instagram", ...] ne publie que ces parties.

Reprises automatiques (17/12/2026, décision de l'utilisateur : « je veux que tout le temps ça parte,
sur tous mes comptes et sur toutes les plateformes ») : si une ou plusieurs sorties échouent,
l'élément reste EN ATTENTE avec « seulement » = les sorties ratées, et le passage suivant
(toutes les 5 min) ne refait que celles-là. Avant chaque reprise, deja_publie() vérifie que la
sortie n'est pas déjà en ligne (jamais de doublon). Au plus ESSAIS_MAX passages et REPRISE_MAX
après le premier essai ; ensuite ÉCHEC (et la Release est gardée pour un renvoi à la main).
"""
import datetime, json, os, subprocess, sys, tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
PLANNING = os.path.join(ICI, "planning.json")
sys.path.insert(0, ICI)
import meta_api  # noqa: E402

RETARD_MAX = datetime.timedelta(hours=12)   # premier essai : pas plus de 12 h après l'heure prévue
REPRISE_MAX = datetime.timedelta(hours=2)   # reprises : jusqu'à 2 h après le premier essai
ESSAIS_MAX = 6
SORTIES = ("reel_instagram", "reel_facebook", "story_instagram", "story_facebook")


def sh(*args):
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(" ".join(args[:3]) + " : " + (r.stderr or r.stdout).strip())
    return r.stdout


def maintenant():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def main():
    plan = json.load(open(PLANNING, encoding="utf-8")) if os.path.exists(PLANNING) else []
    now = datetime.datetime.now(datetime.timezone.utc)
    change = False
    for it in plan:
        if it.get("statut") != "EN ATTENTE":
            continue
        quand = datetime.datetime.fromisoformat(it["heure"])
        if quand > now:
            continue
        essais = int(it.get("essais", 0))
        if essais == 0 and now - quand > RETARD_MAX:
            it["statut"] = "ÉCHEC"
            it["resultat"] = {"ERREUR": f"trop en retard ({now - quand})"}
            change = True
            continue
        compte = it.get("compte")
        print(f"== {it['tag']}" + (f" [{compte}]" if compte else "") + f" ({it.get('nom', '')}) prévu {it['heure']}"
              + (f", reprise n° {essais}" if essais else ""), flush=True)
        a_faire = list(it.get("seulement") or SORTIES)
        resultat = dict(it.get("resultat") or {}) if essais else {}
        resultat.pop("ERREUR", None)
        erreur_globale = None
        with tempfile.TemporaryDirectory() as d:
            try:
                if compte and hasattr(meta_api, "choisir"):
                    meta_api.choisir(compte)
                if essais and not it.get("test"):
                    # reprise : ne jamais refaire ce qui est déjà en ligne
                    depuis = quand - datetime.timedelta(minutes=2)
                    for nom in list(a_faire):
                        trouve = meta_api.deja_publie(nom, it["legende"], depuis)
                        if trouve:
                            print(f"{nom} : déjà en ligne, pas refait ({trouve})", flush=True)
                            resultat[nom] = trouve
                            a_faire.remove(nom)
                if a_faire:
                    sh("gh", "release", "download", it["tag"], "-D", d, "--clobber")
                    video = os.path.join(d, it.get("video", "reel.mp4"))
                    cover = os.path.join(d, it["couverture"]) if it.get("couverture") else None
                    print("fichiers :", {f: os.path.getsize(os.path.join(d, f)) for f in os.listdir(d)}, flush=True)
                    if it.get("test"):
                        resultat = meta_api.test(video, cover)
                        a_faire = []
                    else:
                        leg = os.path.join(d, "legende.txt")
                        open(leg, "w", encoding="utf-8").write(it["legende"])
                        resultat.update(meta_api.tout(video, leg, cover, a_faire))
            except (RuntimeError, SystemExit) as e:
                erreur_globale = str(e)
        if it.get("test"):
            rates = [] if erreur_globale is None else ["test"]
        elif erreur_globale is not None:
            rates = a_faire
        else:
            rates = [n for n in a_faire if "ERREUR" in (resultat.get(n) or {"ERREUR": "absent"})]
        if erreur_globale is not None:
            resultat["ERREUR"] = erreur_globale
        essais += 1
        it.setdefault("premier_essai", maintenant())
        premier = datetime.datetime.fromisoformat(it["premier_essai"])
        it["resultat"] = resultat
        it["essais"] = essais
        it["publie_le"] = maintenant()
        if not rates:
            it["statut"] = "TEST OK" if it.get("test") else "PUBLIÉ"
            it.pop("seulement", None)
        elif not it.get("test") and essais < ESSAIS_MAX and now - premier < REPRISE_MAX:
            it["seulement"] = rates
            it["reprises"] = it.get("reprises", []) + [{"le": maintenant(), "rates": rates}]
            print(f"À REPRENDRE au prochain passage : {rates}", flush=True)
        else:
            it["statut"] = "ÉCHEC"
            it["seulement"] = rates
        print(json.dumps(resultat, ensure_ascii=False, indent=1), flush=True)
        if it["statut"] in ("PUBLIÉ", "TEST OK"):
            try:
                sh("gh", "release", "delete", it["tag"], "--yes", "--cleanup-tag")
                it["videos_supprimees"] = True
            except RuntimeError as e:
                it["videos_supprimees"] = str(e)
        change = True
    if change:
        json.dump(plan, open(PLANNING, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("Modifié" if change else "Rien à publier maintenant")


if __name__ == "__main__":
    main()
