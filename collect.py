#!/usr/bin/env python3
"""Veille patrimoine : collecte quotidienne des atteintes au patrimoine dans le monde.

1. Lit des flux RSS (recherches Google Actualités en anglais et en français + quelques médias spécialisés).
2. Filtre par mots-clés, retire ce qui est déjà connu.
3. Demande à Gemini (offre gratuite) de trier et structurer les articles retenus.
4. Écrit les PROPOSITIONS dans a_valider.json. Rien n'est ajouté à donnees.json.
"""
import json, os, re, sys, time, datetime as dt
import urllib.parse, urllib.request
import feedparser
try:
    from googlenewsdecoder import gnewsdecoder
except Exception:
    gnewsdecoder = None

JOURS = 3             # on regarde les articles des 3 derniers jours
MAX_ARTICLES = 60     # plafond d'articles envoyés au modèle par exécution
PAR_REQUETE = 10      # articles par requête au modèle
MAX_REQUETES = 6      # plafond de requêtes au modèle par exécution (quota gratuit)
MODELES = [os.environ.get("GEMINI_MODEL", "gemini-flash-lite-latest"), "gemini-flash-latest"]
CLE = os.environ.get("GEMINI_API_KEY", "")

FLUX = [
    "https://hyperallergic.com/feed/",
    "https://www.heritagedaily.com/feed",
]
def gnews(q, hl="en-US", gl="US", ceid="US:en"):
    return "https://news.google.com/rss/search?q=%s&hl=%s&gl=%s&ceid=%s" % (urllib.parse.quote(q + " when:3d"), hl, gl, ceid)
FLUX += [gnews(q) for q in [
    '"cultural heritage" destroyed', '"heritage site" damaged', '"historic site" destroyed', "museum looted", "museum damaged strike",
    "archaeological site looted", "UNESCO condemns destruction", "mosque destroyed", "church damaged attack", "monument vandalised",
    '"cultural property" trafficking', "historic building fire", "heritage building demolished", "manuscripts library destroyed",
    "Ukraine cultural heritage damaged", "Gaza heritage destroyed", "West Bank heritage site demolished", "Sudan museum looted",
    "Syria heritage looting", "Yemen heritage damaged", "Lebanon heritage damaged strike", "Afghanistan heritage destroyed",
    "Myanmar heritage destroyed", "Mali Sahel heritage mausoleum", "Blue Shield cultural heritage", "ALIPH cultural heritage",
]]
FLUX += [gnews(q, "fr", "FR", "FR:fr") for q in [
    "patrimoine détruit", "patrimoine endommagé frappe", "monument historique incendie", "musée pillé", "vandalisme monument historique",
    "église incendiée patrimoine", "site archéologique pillage",
]]

LIEU = re.compile(r"(heritage|monument|museum|musee|musée|church|cathedral|mosque|temple|shrine|synagogue|monastery|abbey|archaeolog|archeolog|"
    r"historic|castle|château|chateau|palace|fortress|citadel|cultural propert|cultural site|unesco|library|manuscript|artwork|statue|mural|"
    r"memorial|cemetery|old town|ruins|patrimoine|cathédrale|église|eglise|mosquée|mosquee|bibliothèque|bibliotheque|vestiges)", re.I)
ATTEINTE = re.compile(r"(destroy|damag|strike|shell|bomb|missile|drone|loot|stolen|theft|steal|traffick|vandal|burn|fire|arson|demolish|raze|"
    r"bulldoz|collapse|flood|earthquake|desecrat|deface|graffiti|détruit|detruit|endommag|pill|incend|vol[ée]|dégrad|degrad|démoli|demoli|"
    r"saccag|frappe|bombard|effondr|tag[ée]|dévast|devast|ravag)", re.I)
class MOTS:
    @staticmethod
    def search(t): return bool(LIEU.search(t) and ATTEINTE.search(t))

def charger(chemin, defaut):
    try:
        with open(chemin, encoding="utf-8") as f: return json.load(f)
    except FileNotFoundError: return defaut

def jour(d):
    try: return ["lundi","mardi","mercredi","jeudi","vendredi","samedi","dimanche"][dt.date.fromisoformat(d).weekday()]
    except Exception: return "jour inconnu"

def nettoyer(t): return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t or "")).strip()

def vrai_lien(u):
    if gnewsdecoder and "news.google.com" in u:
        try:
            r = gnewsdecoder(u, interval=2)
            if (r.get("status") or r.get("success")) and r.get("decoded_url"): return r["decoded_url"]
            print("  décodage refusé :", str(r.get("message", r))[:120])
        except Exception as e: print("décodage impossible :", str(e)[:80])
    return u

def coord_ok(lat, lng):
    try: lat, lng = float(lat), float(lng)
    except Exception: return None
    if not (-90 <= lat <= 90 and -180 <= lng <= 180): return None
    if abs(lat) < 0.01 and abs(lng) < 0.01: return None   # (0, 0) : valeur vide
    return [round(lat, 4), round(lng, 4)]

def source_lettre(url, nom):
    t = (url + " " + nom).lower()
    if re.search(r"reuters|apnews|\bap\b|afp|unesco|icomos|iccrom|blueshield|aliph|interpol|\.gov|gouv\.fr|culture\.gouv|\.gov\.", t): return "A"
    if re.search(r"bbc|cnn|al ?jazeera|nytimes|new york times|the ?guardian|lemonde|lefigaro|france24|francetvinfo|dw\.com|kyiv ?independent|ukrinform|timesofisrael|haaretz|"
                 r"washingtonpost|apnews|art ?newspaper|hyperallergic|heritage ?daily|euronews|franceinfo|ouest-france", t): return "B"
    return "C"

def collecter():
    limite = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) - dt.timedelta(days=JOURS)
    vus, out = set(), []
    for u in FLUX:
        try:
            req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
                                                     "Accept": "application/rss+xml, application/xml, text/xml, */*"})
            with urllib.request.urlopen(req, timeout=30) as r: f = feedparser.parse(r.read())
        except Exception as e: print("ECHEC flux (%s) : %s" % (str(e)[:80], u[:110])); continue
        if not f.entries: print("VIDE (0 article dans le flux) :", u[:110]); continue
        n = 0
        for rang, e in enumerate(f.entries):
            lien = e.get("link", "")
            if not lien or lien in vus: continue
            d = e.get("published_parsed") or e.get("updated_parsed")
            if d and dt.datetime(*d[:6]) < limite: continue
            titre, resume = nettoyer(e.get("title")), nettoyer(e.get("summary"))[:600]
            if not MOTS.search(titre + " " + resume): continue
            vus.add(lien); n += 1
            out.append(dict(rang=rang, titre=titre, resume=resume, lien=lien,
                            media=nettoyer(getattr(e, "source", {}).get("title", "")) or f.feed.get("title", ""),
                            publie=dt.datetime(*d[:6]).strftime("%Y-%m-%d") if d else ""))
        print("OK %3d retenus sur %3d lus : %s" % (n, len(f.entries), u[:110]))
    out.sort(key=lambda a: a["rang"])
    return out

PROMPT = """Tu aides à tenir une veille mondiale sur les atteintes au patrimoine culturel (monuments, sites archéologiques, musées, bibliothèques, lieux de culte, patrimoine bâti, œuvres, archives), pour un service de patrimoine.
Retiens un article seulement s'il décrit un ÉVÉNEMENT CONCRET et récent touchant un bien culturel ou historique : bombardement, frappe ou combat qui l'endommage, pillage, vol, trafic, démolition, vandalisme, dégradation volontaire, incendie, catastrophe naturelle (séisme, inondation, tempête) qui l'abîme, effondrement. Retiens aussi les BILANS chiffrés d'organismes officiels (ministère de la Culture, UNESCO, ICOMOS, Blue Shield, ALIPH…) et les RÉACTIONS marquantes (condamnation officielle, mesure de protection d'urgence, financement d'urgence, restitution annoncée).
EXCLUS : restaurations planifiées ou inaugurations, expositions et ventes aux enchères sans lien avec un pillage, destruction d'objets sans valeur patrimoniale (voitures, immeubles ordinaires, commerces sans caractère historique), patrimoine naturel seul (forêts, parcs) sauf si un site culturel est touché, opinions et analyses sans fait nouveau, rappels d'événements anciens (sauf bilan récent), fiction (films, jeux).
DOUBLONS : si plusieurs articles décrivent le même événement, ne produis qu'UN objet, et mets dans "autres" la liste des numéros des autres articles du même événement.
DATES : "date" est la date de l'ÉVÉNEMENT, pas celle de la publication. Chaque article indique sa date de publication et son jour de la semaine : si l'article dit « samedi », « hier », « jeudi », calcule la date réelle à partir de cette publication. Si tu ne peux pas la déduire, mets null.
COORDONNÉES : "lat" et "lng" seulement pour un lieu précis que tu connais avec certitude (ville, village, site connu). Pour un pays entier ou une région vague, mets null. Jamais le centre d'un pays.
Si l'article ne dit pas précisément ce qui a été touché ou où, écris-le dans "resume" et mets "incomplet": true.
Réponds UNIQUEMENT par un tableau JSON, un objet par événement retenu, avec ces champs :
- "n" : numéro de l'article principal
- "autres" : liste de numéros (peut être vide)
- "titre" : titre court en français, qui nomme le lieu et le bien touché
- "date" : AAAA-MM-JJ ou null
- "cat" : "frappe" (bombardement, frappe, combats), "pillage" (pillage, vol, trafic), "demolition" (démolition, vandalisme, destruction volontaire), "sinistre" (incendie, catastrophe naturelle, effondrement), "bilan" (état des lieux, chiffres officiels), "reaction" (condamnation, protection, financement d'urgence, restitution), ou "autre"
- "impact" : 1 (dégâts légers ou bilan), 2 (dégâts notables), 3 (destruction totale ou pillage majeur, bien classé ou protégé), 4 (destruction catastrophique d'un site majeur ou inscrit à l'UNESCO)
- "lieu" : lieu en français (ville, pays), aussi précis que l'article le permet
- "lat", "lng" : voir plus haut
- "resume" : 2 à 4 phrases factuelles en français, uniquement ce que dit l'article
- "incomplet" : true ou false
N'invente rien : si une information manque, mets null. Si aucun article ne convient, réponds [].

ARTICLES :
"""

def appeler(articles, debut):
    texte = PROMPT + "\n".join("[%d] %s | %s | publié %s (%s)\n%s" % (debut + i, a["titre"], a["media"], a["publie"], jour(a["publie"]), a["resume"]) for i, a in enumerate(articles))
    corps = json.dumps({"contents": [{"parts": [{"text": texte}]}],
                        "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"}}).encode()
    for modele in MODELES:
        url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % modele
        for essai in range(4):
            req = urllib.request.Request(url, corps, {"Content-Type": "application/json", "x-goog-api-key": CLE})
            try:
                with urllib.request.urlopen(req, timeout=90) as r:
                    rep = json.load(r)
                t = rep["candidates"][0]["content"]["parts"][0]["text"]
                return json.loads(re.sub(r"^```(?:json)?|```$", "", t.strip()).strip())
            except urllib.error.HTTPError as e:
                msg = e.read().decode(errors="ignore")[:200].replace("\n", " ")
                print("Erreur Gemini %s (%s), essai %d : %s" % (e.code, modele, essai + 1, msg))
                if e.code in (429, 500, 502, 503, 504) and essai < 3: time.sleep(30 * (essai + 1)); continue
                break
            except Exception as e:
                print("Erreur (%s) :" % modele, e)
                if essai < 3: time.sleep(10); continue
                break
    return None

def main():
    if not CLE: sys.exit("GEMINI_API_KEY absente : vérifie le secret GitHub.")
    donnees = charger("donnees.json", {"evenements": [], "actualites": []})
    attente = charger("a_valider.json", {"mise_a_jour": None, "propositions": []})
    vus = charger("vus.json", {})                      # lien -> date d'examen
    aujourdhui = dt.date.today()
    vus = {k: v for k, v in vus.items() if (aujourdhui - dt.date.fromisoformat(v)).days <= 14}
    connus = {n.get("url") for n in donnees.get("actualites", [])} | {p.get("lien") for p in attente["propositions"]} | set(vus)
    connus |= {u for e in donnees.get("evenements", []) for u in re.findall(r"https?://\S+", e.get("source", ""))}
    cand = [a for a in collecter() if a["lien"] not in connus][:MAX_ARTICLES]
    for a in cand:
        a["lien_google"] = a["lien"]; a["lien"] = vrai_lien(a["lien"])
        if "news.google.com" in a["lien_google"]: time.sleep(0.5)
    arts = [a for a in cand if a["lien"] not in connus and a["lien"] not in vus]
    print("décodeur de liens Google disponible :", bool(gnewsdecoder))
    print(len(arts), "articles nouveaux envoyés au modèle")
    ajoutes, echecs = 0, 0
    for k in range(0, min(len(arts), PAR_REQUETE * MAX_REQUETES), PAR_REQUETE):
        lot = arts[k:k + PAR_REQUETE]
        res = appeler(lot, k)
        if res is None:
            echecs += 1; print("Lot %d ignoré (le modèle n'a pas répondu)." % (k // PAR_REQUETE + 1))
            if echecs >= 2: print("Arrêt après 2 échecs consécutifs."); break
            continue
        echecs = 0
        for a in lot: vus[a["lien"]] = aujourdhui.isoformat()
        gardes = set()
        for r in res:
            try: gardes.add(int(r["n"])); gardes |= {int(x) for x in (r.get("autres") or [])}
            except Exception: pass
        for i, a in enumerate(lot):
            print("  %s %s | %s" % ("RETENU " if (k + i) in gardes else "rejeté ", a["titre"][:100], a["media"]))
        for r in res:
            try: a = arts[int(r["n"])]
            except Exception: continue
            autres = []
            for x in (r.get("autres") or []):
                try: autres.append(arts[int(x)])
                except Exception: pass
            c = coord_ok(r.get("lat"), r.get("lng"))
            attente["propositions"].append({
                "date": r.get("date") or a["publie"], "date_incertaine": not r.get("date"),
                "titre": r.get("titre") or a["titre"], "cat": r.get("cat"), "impact": r.get("impact"),
                "lieu": r.get("lieu"), "lat": c[0] if c else None, "lng": c[1] if c else None,
                "resume": r.get("resume"), "incomplet": bool(r.get("incomplet")),
                "src": source_lettre(a["lien"], a["media"]), "info": "2",
                "media": a["media"], "lien": a["lien"],
                "autres_liens": [{"media": x["media"], "lien": x["lien"]} for x in autres],
                "ajoute_le": aujourdhui.isoformat(), "statut": "à vérifier"})
            ajoutes += 1
        time.sleep(5)
    attente["mise_a_jour"] = aujourdhui.isoformat()
    for nom, obj in (("a_valider.json", attente), ("vus.json", vus)):
        with open(nom, "w", encoding="utf-8") as f: json.dump(obj, f, ensure_ascii=False, indent=1)
    print(ajoutes, "propositions ajoutées ; total en attente :", len(attente["propositions"]))

if __name__ == "__main__": main()
