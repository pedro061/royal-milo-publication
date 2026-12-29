"""Exécuté par GitHub Actions : envoie sur YouTube, à l'avance, les reels déjà stockés dans les Releases. PC éteint possible.
Même fichier dans royal-milo-publication et eclosia-publication (29/12/2026, demande de l'utilisateur).

youtube.json :
  {"actif": true, "chaine": "<id attendu>", "langue": "en", "categorie": "15", "pause_jusqu_a": null,
   "videos": [{"tag": "reel-20270110-2058", "heure": "2027-01-10T20:56:00+01:00", "titre": "...", "statut": "EN ATTENTE"}]}
La vidéo vient de la Release <tag> ; la description est la légende du même <tag> dans planning.json.
Chaque vidéo part privée avec une heure de sortie : YouTube la rend publique tout seul.

- Ordre : la sortie la plus proche d'abord. On s'arrête quand YouTube dit que la limite est atteinte, puis pause de 3 h.
- Jamais de doublon : avant tout envoi, la chaîne est relue ; même titre et même heure de sortie = déjà envoyé.
- Une sortie à moins de 20 minutes n'est plus envoyée (statut TROP TARD) : jamais de publication immédiate par erreur.
- Secret : YOUTUBE_JETON (Secrets GitHub). Jamais affiché, jamais écrit dans un fichier.
- python3 youtube_du.py --essai : contrôle le jeton, la chaîne et la file, n'envoie rien.
"""
import datetime, json, os, subprocess, sys, tempfile, time, urllib.error, urllib.parse, urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(ICI, "youtube.json")
API = "https://www.googleapis.com/youtube/v3/"
ENVOI = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status,paidProductPlacementDetails&notifySubscribers=true"
UTC = datetime.timezone.utc
PAUSE = datetime.timedelta(hours=3)          # après un refus : chaque essai refusé peut compter dans la limite du projet
MARGE = datetime.timedelta(minutes=20)
MAX_PAR_PASSAGE, ESSAIS_MAX = 12, 5
LIMITES = ("uploadLimitExceeded", "quotaExceeded", "rateLimitExceeded", "dailyLimitExceeded", "Video Uploads per day")


class Limite(Exception): pass


class Refus(Exception): pass


def maintenant(): return datetime.datetime.now(UTC)


def iso(t): return t.isoformat(timespec="seconds")


def requete(url, methode="GET", corps=None, entetes=None, delai=60):
    r = urllib.request.Request(url, data=corps, method=methode, headers=entetes or {})
    with urllib.request.urlopen(r, timeout=delai) as x:
        return x.status, dict((k.lower(), v) for k, v in x.headers.items()), x.read()


def raison(e):
    """Raison lisible d'une erreur Google. Ne contient jamais le jeton."""
    try:
        d = json.loads(e.read().decode("utf-8"))["error"]
        if isinstance(d, str): return d
        return f"{(d.get('errors') or [{}])[0].get('reason', '')} : {d.get('message', '')}"[:300]
    except Exception:
        return f"HTTP {getattr(e, 'code', '?')}"


def acces():
    j = json.loads(os.environ["YOUTUBE_JETON"])
    corps = urllib.parse.urlencode({"client_id": j["client_id"], "client_secret": j["client_secret"],
                                    "refresh_token": j["refresh_token"], "grant_type": "refresh_token"}).encode()
    try:
        _, _, b = requete("https://oauth2.googleapis.com/token", "POST", corps, {"Content-Type": "application/x-www-form-urlencoded"})
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Autorisation YouTube refusée par Google ({raison(e)}) : à refaire sur le PC, puis remettre le secret YOUTUBE_JETON.")
    t = json.loads(b)["access_token"]
    print(f"::add-mask::{t}", flush=True)     # GitHub masque cette valeur dans les journaux
    return t


def lire(t, chemin, **p):
    for k in range(4):
        try:
            return json.loads(requete(API + chemin + "?" + urllib.parse.urlencode(p), entetes={"Authorization": f"Bearer {t}"})[2])
        except urllib.error.HTTPError as e:
            if e.code >= 500 and k < 3: time.sleep(3 * (k + 1)); continue
            raise SystemExit(f"Lecture YouTube impossible ({chemin}) : {raison(e)}")
        except (urllib.error.URLError, TimeoutError):
            if k == 3: raise
            time.sleep(3 * (k + 1))


def deja_en_ligne(t, chaine):
    """{(titre, heure de sortie à la minute)} -> id, pour toute la chaîne. La liste de YouTube répète ou oublie des vidéos
    d'une page à l'autre : elle est relue avec plusieurs tailles de page jusqu'au total annoncé."""
    c = lire(t, "channels", part="snippet,contentDetails", mine="true").get("items") or []
    if not c or c[0]["id"] != chaine: raise SystemExit("Le jeton ne correspond pas à la chaîne attendue : rien n'est envoyé.")
    pl, ids, total = c[0]["contentDetails"]["relatedPlaylists"]["uploads"], {}, 1
    for taille in (50, 30, 20, 40, 10):
        page = None
        while len(ids) < total:
            p = {"part": "contentDetails", "playlistId": pl, "maxResults": taille}
            if page: p["pageToken"] = page
            r = lire(t, "playlistItems", **p); total = r["pageInfo"]["totalResults"]
            ids.update(dict.fromkeys(i["contentDetails"]["videoId"] for i in r.get("items", []))); page = r.get("nextPageToken")
            if not page: break
        if len(ids) >= total: break
    if len(ids) < total: print(f"Attention : {total - len(ids)} vidéo(s) de la chaîne non listée(s) par YouTube", flush=True)
    L, D = list(ids), {}
    for k in range(0, len(L), 50):
        for v in lire(t, "videos", part="snippet,status", id=",".join(L[k:k + 50])).get("items", []):
            q = v["status"].get("publishAt") or v["snippet"]["publishedAt"]
            D[(v["snippet"]["title"].strip(), q[:16])] = v["id"]
    print(f"Chaîne « {c[0]['snippet']['title']} » : {len(D)} vidéo(s) lue(s)", flush=True)
    return D


def cle(v): return v["titre"].strip(), datetime.datetime.fromisoformat(v["heure"]).astimezone(UTC).strftime("%Y-%m-%dT%H:%M")


def televerser(t, corps, video):
    taille = os.path.getsize(video); h = {"Authorization": f"Bearer {t}"}
    try:
        _, en, _ = requete(ENVOI, "POST", json.dumps(corps).encode("utf-8"),
                           {**h, "Content-Type": "application/json; charset=UTF-8", "X-Upload-Content-Length": str(taille), "X-Upload-Content-Type": "video/mp4"})
    except urllib.error.HTTPError as e:
        r = raison(e)
        raise (Limite if any(x in r for x in LIMITES) else Refus)(r)
    session, debut = en["location"], 0
    for essai in range(6):
        try:
            with open(video, "rb") as f: f.seek(debut); bloc = f.read()
            e = {**h, "Content-Type": "video/mp4"}
            if debut: e["Content-Range"] = f"bytes {debut}-{taille - 1}/{taille}"
            return json.loads(requete(session, "PUT", bloc, e, 900)[2])["id"]
        except urllib.error.HTTPError as e:
            if e.code < 500:
                r = raison(e); raise (Limite if any(x in r for x in LIMITES) else Refus)(r)
        except (urllib.error.URLError, TimeoutError, ConnectionError): pass
        time.sleep(5 * (essai + 1))
        try:                                 # où en est l'envoi ? jamais de nouvelle session : ce serait un doublon
            _, _, b = requete(session, "PUT", b"", {**h, "Content-Range": f"bytes */{taille}"})
            return json.loads(b)["id"]
        except urllib.error.HTTPError as e:
            if e.code == 308: g = e.headers.get("Range"); debut = int(g.rsplit("-", 1)[1]) + 1 if g else 0
        except (urllib.error.URLError, TimeoutError, ConnectionError): pass
    raise Refus("envoi interrompu 6 fois, à vérifier au prochain passage")


def main():
    essai = "--essai" in sys.argv
    Y = json.load(open(FILE, encoding="utf-8")) if os.path.exists(FILE) else {}
    if not Y: return print("Pas de youtube.json : rien à faire")
    if not os.environ.get("YOUTUBE_JETON"): return print("Secret YOUTUBE_JETON absent : rien à faire")
    if not essai and not Y.get("actif"): return print("youtube.json n'est pas actif : rien à faire")
    if not essai and Y.get("pause_jusqu_a") and datetime.datetime.fromisoformat(Y["pause_jusqu_a"]) > maintenant():
        return print(f"Limite YouTube atteinte tout à l'heure : pause jusqu'à {Y['pause_jusqu_a']}")
    A = sorted((v for v in Y["videos"] if v["statut"] == "EN ATTENTE"), key=lambda v: datetime.datetime.fromisoformat(v["heure"]))
    if not A and not essai: return print("Aucune vidéo en attente")
    legendes = {x["tag"]: x["legende"] for x in json.load(open(os.path.join(ICI, "planning.json"), encoding="utf-8"))}
    t = acces(); D = deja_en_ligne(t, Y["chaine"])
    if essai:
        print(f"ESSAI : {len(A)} en attente, {sum(cle(v) in D for v in A)} déjà sur la chaîne, {sum(v['tag'] not in legendes for v in A)} sans légende")
        if A:
            r = subprocess.run(["gh", "release", "view", A[0]["tag"], "--json", "assets"], capture_output=True, text=True)
            print("Première :", A[0]["heure"], A[0]["titre"], "| fichiers :", [x["name"] for x in json.loads(r.stdout)["assets"]] if r.returncode == 0 else "Release introuvable")
        return print("Essai terminé : rien n'a été envoyé")
    Y["pause_jusqu_a"] = None; faits = 0
    def garder(): json.dump(Y, open(FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for v in A:
        if faits >= MAX_PAR_PASSAGE: break
        quand = datetime.datetime.fromisoformat(v["heure"])
        if cle(v) in D: v.update(statut="ENVOYÉ", id=D[cle(v)], note="déjà sur la chaîne"); garder(); continue
        if quand < maintenant() + MARGE: v["statut"] = "TROP TARD"; garder(); continue
        try:
            if v["tag"] not in legendes: raise Refus("légende introuvable dans planning.json")
            with tempfile.TemporaryDirectory() as d:
                r = subprocess.run(["gh", "release", "download", v["tag"], "-D", d, "-p", "*.mp4"], capture_output=True, text=True)
                m = [f for f in os.listdir(d) if f.endswith(".mp4")]
                if r.returncode or not m: raise Refus("vidéo introuvable dans la Release")
                corps = {"snippet": {"title": v["titre"], "description": legendes[v["tag"]].strip(), "categoryId": Y["categorie"],
                                     "defaultLanguage": Y["langue"], "defaultAudioLanguage": Y["langue"]},
                         "status": {"privacyStatus": "private", "publishAt": quand.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                                    "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True, "embeddable": True},
                         "paidProductPlacementDetails": {"hasPaidProductPlacement": False}}
                v["id"] = televerser(t, corps, os.path.join(d, m[0]))
            v.update(statut="ENVOYÉ", envoye_le=iso(maintenant())); v.pop("erreur", None); faits += 1
            print(f"ENVOYÉ {v['tag']} https://youtu.be/{v['id']} sortie {v['heure']}", flush=True)
        except Limite as e:
            Y["pause_jusqu_a"] = iso(maintenant() + PAUSE); garder(); print(f"Limite YouTube atteinte ({e}) : pause de 3 h", flush=True); break
        except Refus as e:
            v["essais"] = v.get("essais", 0) + 1; v["erreur"] = str(e)[:300]
            if v["essais"] >= ESSAIS_MAX: v["statut"] = "ÉCHEC"
            print(f"REFUSÉ {v['tag']} : {e}", flush=True); garder()
            if v["essais"] < ESSAIS_MAX and "interrompu" in str(e): break     # relire la chaîne avant de recommencer
        garder()
    garder(); print(f"{faits} vidéo(s) envoyée(s), {sum(v['statut'] == 'EN ATTENTE' for v in Y['videos'])} en attente")


if __name__ == "__main__":
    main()
