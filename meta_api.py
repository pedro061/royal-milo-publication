"""Outils API Meta pour Royal Milo (lit meta-api.txt ; ne jamais afficher le token).

Publie sur les 4 : reel Instagram, story Instagram, reel Facebook (Page), story Facebook (Page).

Usage :
  python meta_api.py followers
  python meta_api.py comments <media_id>
  python meta_api.py reply <comment_id> "texte"
  python meta_api.py comment <media_id> "texte"
  python meta_api.py reel <video.mp4> "legende" [couverture.jpg]   reel Instagram MAINTENANT
  python meta_api.py story <video.mp4>                             story Instagram MAINTENANT
  python meta_api.py fbreel <video.mp4> "legende" [couverture.jpg] reel Facebook MAINTENANT
  python meta_api.py fbstory <video.mp4>                           story Facebook MAINTENANT
  python meta_api.py tout <video.mp4> <legende.txt> [couverture.jpg]
        -> les 4 d'un coup (reel IG, reel FB, puis stories IG + FB)
  python meta_api.py programmer "AAAA-MM-JJ HH:MM" <video.mp4> <legende.txt> [couverture.jpg]
        -> crée une tâche Windows qui lance « tout » à l'heure dite (le PC doit être allumé)
  python meta_api.py test <video.mp4> [couverture.jpg]
        -> vérifie toute la chaîne SANS RIEN PUBLIER

Notes :
- L'API Instagram ne sait pas programmer : « programmer » passe par le Planificateur de tâches Windows.
- La couverture Instagram doit être une URL publique : on l'importe en photo NON publiée sur la Page
  et on donne son URL à Instagram. Côté Facebook, elle est envoyée en miniature de la vidéo.
"""
import datetime, json, os, subprocess, sys, time, urllib.parse, urllib.request, uuid

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

V = "v21.0"
BASE = f"https://graph.facebook.com/{V}"
CFG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "meta-api.txt")
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "meta-api.log")


def cfg():
    """Clé lue dans l'environnement (GitHub Actions : secret META_TOKEN) ou dans meta-api.txt (PC)."""
    if os.environ.get("META_TOKEN"):
        return {"TOKEN": os.environ["META_TOKEN"].strip(),
                "IG_USER_ID": os.environ.get("IG_USER_ID", "17841423876359966"),
                "PAGE_ID": os.environ.get("PAGE_ID", "1521116437741178")}
    c = {}
    for line in open(CFG, encoding="utf-8-sig"):
        if "=" in line:
            k, v = line.split("=", 1)
            c[k.strip()] = v.strip()
    return c


C = cfg()
TOKEN, IG = C["TOKEN"], C["IG_USER_ID"]
PAGE = C.get("PAGE_ID", "1521116437741178")
_PT = None


def log(msg):
    line = f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def _clean(s):
    s = str(s).replace(TOKEN, "***")
    if _PT:
        s = s.replace(_PT, "***")
    return s


def _open(req, timeout=300):
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        raise SystemExit("ERREUR API: " + _clean(e.read().decode()))


def call(method, url, data=None, token=None):
    data = dict(data or {}, access_token=token or TOKEN)
    if method == "GET":
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(data)
        body = None
    else:
        body = urllib.parse.urlencode(data).encode()
    return _open(urllib.request.Request(url, data=body, method=method))


def multipart(url, fields, file_field, path, token):
    b = uuid.uuid4().hex
    parts = []
    for k, v in dict(fields, access_token=token).items():
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    ctype = "image/png" if path.lower().endswith(".png") else "image/jpeg"
    parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{file_field}"; '
                 f'filename="{os.path.basename(path)}"\r\nContent-Type: {ctype}\r\n\r\n'.encode())
    parts.append(open(path, "rb").read() + b"\r\n")
    parts.append(f"--{b}--\r\n".encode())
    req = urllib.request.Request(url, data=b"".join(parts), method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    return _open(req)


def page_token():
    global _PT
    if not _PT:
        r = call("GET", f"{BASE}/{PAGE}", {"fields": "access_token"})
        _PT = r["access_token"]
    return _PT


def rupload(url, path, token, essais=3):
    raw = open(path, "rb").read()
    req = urllib.request.Request(url, data=raw, method="POST", headers={
        "Authorization": "OAuth " + token, "offset": "0", "file_size": str(len(raw)),
        "Content-Type": "application/octet-stream"})
    etape = url.split("rupload.facebook.com/")[-1].split("/")[0]
    erreurs = []
    for essai in range(essais):
        try:
            return _open(req, timeout=900)
        except SystemExit as e:
            erreurs.append(str(e))
            if essai == essais - 1:
                # la première erreur est la vraie cause ; les suivantes disent souvent « déjà reçu »
                raise SystemExit(f"[{etape}, {len(raw)} octets] " + " || ".join(erreurs))
            time.sleep(10)


# ---------- lecture / commentaires ----------

def followers():
    return call("GET", f"{BASE}/{IG}", {"fields": "username,followers_count,media_count"})["followers_count"]


def comments(media_id):
    return call("GET", f"{BASE}/{media_id}/comments",
                {"fields": "id,text,username,timestamp,replies{text,username}"}).get("data", [])


def reply(comment_id, text):
    return call("POST", f"{BASE}/{comment_id}/replies", {"message": text})


def comment(media_id, text):
    return call("POST", f"{BASE}/{media_id}/comments", {"message": text})


# ---------- couverture ----------

def cover_url(cover):
    """Importe la couverture en photo NON publiée sur la Page et renvoie son URL publique."""
    r = multipart(f"{BASE}/{PAGE}/photos", {"published": "false", "temporary": "true"}, "source",
                  cover, page_token())
    imgs = call("GET", f"{BASE}/{r['id']}", {"fields": "images"}, page_token()).get("images", [])
    if not imgs:
        raise SystemExit("Couverture : URL introuvable")
    return max(imgs, key=lambda i: i.get("width", 0))["source"]


# ---------- Instagram ----------

def _ig_wait(container, tries=120):
    for _ in range(tries):
        s = call("GET", f"{BASE}/{container}", {"fields": "status_code,status"})
        if s.get("status_code") == "FINISHED":
            return
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            raise SystemExit("Traitement Instagram échoué: " + json.dumps(s))
        time.sleep(5)
    raise SystemExit("Délai dépassé pendant le traitement Instagram")


def ig_container(media_type, path, caption=None, cover=None, essais=3, essai_abonnes=False):
    """Un conteneur Instagram ne reçoit qu'un envoi : en cas d'échec, on en recrée un neuf.
    17/12/2026 : r014 refusé (« The ig container is not in the status to upload a video ») parce que
    l'ancien code renvoyait la vidéo 3 fois dans le même conteneur. Repris des 10 comptes (20 s d'attente)."""
    data = {"media_type": media_type, "upload_type": "resumable"}
    if caption:
        data["caption"] = caption
    if media_type == "REELS":
        data["share_to_feed"] = "true"
        if cover:
            data["cover_url"] = cover_url(cover)
        if essai_abonnes:   # 02/01/2027 : « reel d'essai », vu seulement par les non-abonnés, absent du profil
            data["trial_params"] = json.dumps({"graduation_strategy": "MANUAL"})
    erreurs = []
    for essai in range(essais):
        try:
            cid = call("POST", f"{BASE}/{IG}/media", data)["id"]
            time.sleep(20)
            rupload(f"https://rupload.facebook.com/ig-api-upload/{V}/{cid}", path, TOKEN, essais=1)
            _ig_wait(cid)
            return cid
        except SystemExit as e:
            erreurs.append(str(e))
            log(f"essai {essai + 1} {media_type} : {e}")
            time.sleep(15)
    raise SystemExit(" || ".join(erreurs))


def ig_publish(cid):
    return call("POST", f"{BASE}/{IG}/media_publish", {"creation_id": cid})


def reel(path, caption, cover=None):
    return ig_publish(ig_container("REELS", path, caption, cover))


def reel_essai(path, caption, cover=None):
    """Reel d'essai Instagram (compte pro d'au moins 200 abonnés). MANUAL : ne passe jamais seul sur le profil."""
    return ig_publish(ig_container("REELS", path, caption, cover, essai_abonnes=True))


def story(path):
    return ig_publish(ig_container("STORIES", path))


# ---------- Facebook (Page) ----------

def _fb_start(kind):
    r = call("POST", f"{BASE}/{PAGE}/{kind}", {"upload_phase": "start"}, page_token())
    return r["video_id"], r.get("upload_url") or f"https://rupload.facebook.com/video-upload/{V}/{r['video_id']}"


def _fb_wait_upload(vid, tries=120):
    for _ in range(tries):
        s = call("GET", f"{BASE}/{vid}", {"fields": "status"}, page_token()).get("status", {})
        up = (s.get("uploading_phase") or {}).get("status")
        if up == "complete" or s.get("video_status") in ("ready", "upload_complete", "processing"):
            return s
        if s.get("video_status") == "error" or up == "error":
            raise SystemExit("Upload Facebook échoué: " + json.dumps(s))
        time.sleep(3)
    raise SystemExit("Délai dépassé pendant l'upload Facebook")


def fb_reel(path, caption, cover=None, state="PUBLISHED"):
    vid, url = _fb_start("video_reels")
    rupload(url, path, page_token())
    _fb_wait_upload(vid)
    if cover:
        multipart(f"{BASE}/{vid}/thumbnails", {"is_preferred": "true"}, "source", cover, page_token())
    r = call("POST", f"{BASE}/{PAGE}/video_reels",
             {"upload_phase": "finish", "video_id": vid, "video_state": state, "description": caption},
             page_token())
    r["video_id"] = vid
    return r


def fb_story(path):
    vid, url = _fb_start("video_stories")
    rupload(url, path, page_token())
    _fb_wait_upload(vid)
    return call("POST", f"{BASE}/{PAGE}/video_stories",
                {"upload_phase": "finish", "video_id": vid}, page_token())


# ---------- déjà en ligne ? (avant une reprise, pour ne jamais publier en double) ----------

def _date(s):
    if s is None:
        return None
    s = str(s)
    if s.isdigit():
        return datetime.datetime.fromtimestamp(int(s), datetime.timezone.utc)
    for f in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S.%f%z"):
        try:
            return datetime.datetime.strptime(s, f)
        except ValueError:
            pass
    return None


def deja_publie(nom, caption, depuis):
    """Cherche si la sortie <nom> est déjà en ligne depuis <depuis> (datetime avec fuseau).
    Renvoie une description de ce qui a été trouvé, ou None. En cas de doute (API muette) : None.
    17/12/2026 : sert aux reprises automatiques de publier_du.py."""
    debut = (caption or "").strip()[:60]
    try:
        if nom in ("reel_instagram", "reel_instagram_essai"):
            for m in call("GET", f"{BASE}/{IG}/media", {"fields": "id,caption,timestamp", "limit": "15"}).get("data", []):
                t = _date(m.get("timestamp"))
                if t and t >= depuis and (m.get("caption") or "").strip()[:60] == debut:
                    return {"id": m["id"], "deja_en_ligne": True}
        elif nom == "reel_facebook":
            for m in call("GET", f"{BASE}/{PAGE}/video_reels", {"fields": "id,description,created_time", "limit": "15"},
                          page_token()).get("data", []):
                t = _date(m.get("created_time"))
                if t and t >= depuis and (m.get("description") or "").strip()[:60] == debut:
                    return {"video_id": m["id"], "deja_en_ligne": True}
        elif nom == "story_instagram":
            for m in call("GET", f"{BASE}/{IG}/stories", {"fields": "id,timestamp"}).get("data", []):
                t = _date(m.get("timestamp"))
                if t and t >= depuis:
                    return {"id": m["id"], "deja_en_ligne": True}
        elif nom == "story_facebook":
            for m in call("GET", f"{BASE}/{PAGE}/stories", {}, page_token()).get("data", []):
                t = _date(m.get("creation_time") or m.get("created_time"))
                if t and t >= depuis:
                    return {"post_id": m.get("post_id") or m.get("id"), "deja_en_ligne": True}
    except SystemExit as e:
        log(f"deja_publie {nom} : vérification impossible ({e})")
    return None


# ---------- les 4 ----------

def tout(path, legende_file, cover=None, seulement=None):
    """seulement : liste de noms (ex. ["reel_instagram"]) pour ne refaire que ceux-là (reprise après un échec)."""
    caption = open(legende_file, encoding="utf-8-sig").read()
    res = {}
    for nom, fn in (("reel_instagram", lambda: reel(path, caption, cover)),
                    ("reel_instagram_essai", lambda: reel_essai(path, caption, cover)),
                    ("reel_facebook", lambda: fb_reel(path, caption, cover)),
                    ("story_instagram", lambda: story(path)),
                    ("story_facebook", lambda: fb_story(path))):
        if seulement and nom not in seulement:
            continue
        if nom == "reel_instagram_essai" and not seulement:
            continue   # jamais dans « les 4 » : seulement si on le demande par son nom
        try:
            res[nom] = fn()
            log(f"OK {nom}: {json.dumps(res[nom])}")
        except SystemExit as e:
            res[nom] = {"ERREUR": str(e)}
            log(f"ECHEC {nom}: {e}")
    return res


def programmer(quand, path, legende_file, cover=None):
    dt = datetime.datetime.strptime(quand, "%Y-%m-%d %H:%M")
    if dt <= datetime.datetime.now():
        raise SystemExit("L'heure est déjà passée")
    args = [sys.executable, "-I", os.path.abspath(__file__), "tout",
            os.path.abspath(path), os.path.abspath(legende_file)]
    if cover:
        args.append(os.path.abspath(cover))
    cmd = subprocess.list2cmdline(args)
    nom = f"RoyalMilo_{dt:%Y%m%d_%H%M}"
    out = subprocess.run(["schtasks", "/Create", "/F", "/SC", "ONCE", "/TN", nom, "/TR", cmd,
                          "/SD", dt.strftime("%d/%m/%Y"), "/ST", dt.strftime("%H:%M")],
                         capture_output=True, text=True)
    if out.returncode:
        raise SystemExit("schtasks: " + (out.stderr or out.stdout))
    log(f"PROGRAMMÉ {nom} -> {cmd}")
    return nom


# ---------- test sans publication ----------

def test(path, cover=None):
    """Vérifie les 4 chaînes sans rien rendre public."""
    out = {"fichier": f"{os.path.basename(path)} {os.path.getsize(path)} octets"}
    out["instagram"] = call("GET", f"{BASE}/{IG}", {"fields": "username,followers_count"})
    out["page"] = call("GET", f"{BASE}/{PAGE}", {"fields": "name,instagram_business_account{username}"},
                       page_token())
    if cover:
        out["couverture_url"] = "ok" if cover_url(cover).startswith("http") else "KO"
    out["reel_instagram_conteneur"] = ig_container("REELS", path, "TEST - non publié", cover)
    out["story_instagram_conteneur"] = ig_container("STORIES", path)
    r = fb_reel(path, "TEST - brouillon", cover, state="DRAFT")
    out["reel_facebook_brouillon"] = r
    try:
        call("DELETE", f"{BASE}/{r['video_id']}", {}, page_token())
        out["reel_facebook_brouillon_supprime"] = True
    except SystemExit as e:
        out["reel_facebook_brouillon_supprime"] = str(e)
    vid, url = _fb_start("video_stories")
    rupload(url, path, page_token())
    out["story_facebook_upload"] = _fb_wait_upload(vid)
    out["NOTE"] = "Conteneurs Instagram créés mais NON publiés (ils expirent en 24 h). Story Facebook importée mais NON publiée."
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    p = lambda o: print(json.dumps(o, ensure_ascii=False, indent=1))
    if not a:
        print(__doc__)
    elif a[0] == "followers":
        print(followers())
    elif a[0] == "comments":
        p(comments(a[1]))
    elif a[0] == "reply":
        p(reply(a[1], a[2]))
    elif a[0] == "comment":
        p(comment(a[1], a[2]))
    elif a[0] == "reel":
        p(reel(a[1], a[2], a[3] if len(a) > 3 else None))
    elif a[0] == "story":
        p(story(a[1]))
    elif a[0] == "fbreel":
        p(fb_reel(a[1], a[2], a[3] if len(a) > 3 else None))
    elif a[0] == "fbstory":
        p(fb_story(a[1]))
    elif a[0] == "tout":
        p(tout(a[1], a[2], a[3] if len(a) > 3 else None))
    elif a[0] == "programmer":
        print(programmer(a[1], a[2], a[3], a[4] if len(a) > 4 else None))
    elif a[0] == "test":
        p(test(a[1], a[2] if len(a) > 2 else None))
    else:
        print(__doc__)
