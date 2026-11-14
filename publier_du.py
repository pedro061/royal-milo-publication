"""Exécuté par GitHub Actions : publie les reels dont l'heure est arrivée.

planning.json = liste d'éléments :
  {"tag": "reel-20261115-1200", "heure": "2026-11-15T12:00:00+01:00", "nom": "...",
   "legende": "...", "video": "reel.mp4", "couverture": "couverture.jpg",
   "test": false, "statut": "EN ATTENTE", "resultat": {}}

Pour chaque élément EN ATTENTE dont l'heure est passée (et pas de plus de 12 h) :
télécharge les fichiers de la Release <tag>, publie les 4 (reel + story Instagram, reel + story
Facebook) avec meta_api.py, note le résultat, puis supprime la Release (les vidéos).
Un élément « test » vérifie la chaîne sans rien publier.
"""
import datetime, json, os, subprocess, sys, tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
PLANNING = os.path.join(ICI, "planning.json")
sys.path.insert(0, ICI)
import meta_api  # noqa: E402

RETARD_MAX = datetime.timedelta(hours=12)


def sh(*args):
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(" ".join(args[:3]) + " : " + (r.stderr or r.stdout).strip())
    return r.stdout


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
        if now - quand > RETARD_MAX:
            it["statut"] = "ÉCHEC"
            it["resultat"] = {"ERREUR": f"trop en retard ({now - quand})"}
            change = True
            continue
        print(f"== {it['tag']} ({it.get('nom', '')}) prévu {it['heure']}", flush=True)
        with tempfile.TemporaryDirectory() as d:
            try:
                sh("gh", "release", "download", it["tag"], "-D", d)
                video = os.path.join(d, it.get("video", "reel.mp4"))
                cover = os.path.join(d, it["couverture"]) if it.get("couverture") else None
                print("fichiers :", {f: os.path.getsize(os.path.join(d, f)) for f in os.listdir(d)}, flush=True)
                if it.get("test"):
                    res = meta_api.test(video, cover)
                    ok = True
                else:
                    leg = os.path.join(d, "legende.txt")
                    open(leg, "w", encoding="utf-8").write(it["legende"])
                    res = meta_api.tout(video, leg, cover)
                    ok = all("ERREUR" not in (v or {}) for v in res.values())
            except (RuntimeError, SystemExit) as e:
                res, ok = {"ERREUR": str(e)}, False
        it["resultat"] = res
        it["publie_le"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        it["statut"] = ("TEST OK" if it.get("test") else "PUBLIÉ") if ok else "ÉCHEC"
        print(json.dumps(res, ensure_ascii=False, indent=1), flush=True)
        if ok:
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
