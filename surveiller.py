"""Contrôles lancés par cron-job.org (workflow surveiller.yml). Un échec fait échouer le
workflow : GitHub envoie alors un e-mail. N'affiche jamais le jeton.

  python3 surveiller.py jeton    -> le jeton Meta marche-t-il encore (Instagram + Page Facebook) ?
  python3 surveiller.py rapport  -> les créneaux des dernières 26 h sont-ils bien PUBLIÉS, sans erreur ?
"""
import datetime, json, os, sys

ICI = os.path.dirname(os.path.abspath(__file__))
PLANNING = os.path.join(ICI, "planning.json")
MARGE = datetime.timedelta(minutes=20)    # délai laissé au déclencheur (toutes les 5 min) + publication
FENETRE = datetime.timedelta(hours=26)    # le rapport quotidien regarde la veille au soir et aujourd'hui
IGNORES = {"STAND-BY", "TEST OK"}


def jeton():
    sys.path.insert(0, ICI)
    import meta_api
    try:
        ig = meta_api.call("GET", f"{meta_api.BASE}/{meta_api.IG}", {"fields": "username,followers_count"})
        meta_api.page_token()
    except SystemExit as e:  # meta_api lève SystemExit("ERREUR API: ...") ; le message est déjà nettoyé
        print("JETON META EN PANNE :", e)
        return 1
    print(f"Jeton Meta OK : @{ig.get('username')} ({ig.get('followers_count')} abonnés), Page Facebook OK")
    return 0


def rapport():
    plan = json.load(open(PLANNING, encoding="utf-8")) if os.path.exists(PLANNING) else []
    now = datetime.datetime.now(datetime.timezone.utc)
    problemes, vus = [], 0
    for it in plan:
        quand = datetime.datetime.fromisoformat(it["heure"])
        statut = it.get("statut", "")
        if statut in IGNORES or quand > now - MARGE:
            continue
        en_retard = statut == "EN ATTENTE"
        if not en_retard and now - quand > FENETRE:
            continue
        vus += 1
        res = it.get("resultat") or {}
        erreurs = sorted(k for k, v in res.items() if k == "ERREUR" or "ERREUR" in (v or {}))
        if en_retard:
            problemes.append(f"{it['heure'][:16]} {it.get('nom', '')} : toujours EN ATTENTE (pas publié)")
        elif not statut.startswith("PUBLIÉ") or erreurs:
            problemes.append(f"{it['heure'][:16]} {it.get('nom', '')} : {statut}, erreurs sur {erreurs or '?'}")
        else:
            print(f"OK  {it['heure'][:16]} {it.get('nom', '')} : {', '.join(res) or statut}")
    for p in problemes:
        print("PROBLÈME", p)
    print(f"{vus} créneau(x) vérifié(s), {len(problemes)} problème(s)")
    return 1 if problemes else 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode not in ("jeton", "rapport"):
        raise SystemExit(__doc__)
    sys.exit(jeton() if mode == "jeton" else rapport())
