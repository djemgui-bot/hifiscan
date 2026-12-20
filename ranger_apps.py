#!/usr/bin/env python3
"""Range les applications de l'écran d'accueil d'un Android dans des dossiers
par catégorie (Réseaux sociaux, Photo & vidéo, Jeux…).

Deux modes :
  • aperçu (par défaut, sans root) : liste les applications du téléphone et
    montre dans quel dossier chacune irait. Rien n'est modifié.
  • --appliquer (root nécessaire) : réécrit la disposition de l'écran
    d'accueil dans la base du launcher (Launcher3, Pixel Launcher et launchers
    dérivés). La disposition actuelle est d'abord sauvegardée sur
    l'ordinateur, dans le dossier « sauvegardes ».

Ce qui ne bouge pas : le dock (barre du bas), les widgets et les raccourcis
posés sur l'écran d'accueil. Les applications posées sur l'écran et celles
des dossiers existants sont regroupées dans de nouveaux dossiers.

Usage :
    python3 ranger_apps.py                      # aperçu
    python3 ranger_apps.py --appliquer          # range l'écran d'accueil
    python3 ranger_apps.py --appliquer --toutes # ajoute aussi les apps qui ne
                                                # sont que dans le tiroir
    python3 ranger_apps.py --restaurer sauvegardes/launcher-....db

Pour changer la catégorie d'une application, crée un fichier JSON
{"com.exemple.app": "Outils"} et passe-le avec --categories fichier.json.

Seulement Python 3.8+ (bibliothèque standard) et adb.
"""

import argparse
import datetime
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

AUTRES = "Autres"

# Applications connues : nom de paquet exact -> catégorie.
PAQUETS = {
    # Réseaux sociaux
    "com.facebook.katana": "Réseaux sociaux",
    "com.facebook.lite": "Réseaux sociaux",
    "com.instagram.android": "Réseaux sociaux",
    "com.instagram.barcelona": "Réseaux sociaux",
    "com.twitter.android": "Réseaux sociaux",
    "com.zhiliaoapp.musically": "Réseaux sociaux",
    "com.ss.android.ugc.trill": "Réseaux sociaux",
    "com.snapchat.android": "Réseaux sociaux",
    "com.linkedin.android": "Réseaux sociaux",
    "com.pinterest": "Réseaux sociaux",
    "com.reddit.frontpage": "Réseaux sociaux",
    "com.bereal.ft": "Réseaux sociaux",
    "com.tumblr": "Réseaux sociaux",
    "org.joinmastodon.android": "Réseaux sociaux",
    "xyz.blueskyweb.app": "Réseaux sociaux",
    # Messagerie
    "com.whatsapp": "Messagerie",
    "com.whatsapp.w4b": "Messagerie",
    "com.facebook.orca": "Messagerie",
    "org.telegram.messenger": "Messagerie",
    "org.thoughtcrime.securesms": "Messagerie",
    "com.discord": "Messagerie",
    "com.viber.voip": "Messagerie",
    "com.skype.raider": "Messagerie",
    "jp.naver.line.android": "Messagerie",
    "com.tencent.mm": "Messagerie",
    "com.google.android.apps.messaging": "Messagerie",
    "com.samsung.android.messaging": "Messagerie",
    "com.google.android.gm": "Messagerie",
    "com.microsoft.office.outlook": "Messagerie",
    "ch.protonmail.android": "Messagerie",
    "com.google.android.apps.tachyon": "Messagerie",
    "us.zoom.videomeetings": "Messagerie",
    "com.microsoft.teams": "Messagerie",
    "com.Slack": "Messagerie",
    # Photo & vidéo
    "com.google.android.apps.photos": "Photo & vidéo",
    "com.google.android.GoogleCamera": "Photo & vidéo",
    "com.sec.android.app.camera": "Photo & vidéo",
    "com.sec.android.gallery3d": "Photo & vidéo",
    "com.miui.gallery": "Photo & vidéo",
    "com.adobe.lrmobile": "Photo & vidéo",
    "com.picsart.studio": "Photo & vidéo",
    "com.niksoftware.snapseed": "Photo & vidéo",
    "com.lemon.lvoverseas": "Photo & vidéo",
    "com.vsco.cam": "Photo & vidéo",
    # Musique & audio
    "com.spotify.music": "Musique & audio",
    "com.deezer.android.app": "Musique & audio",
    "com.google.android.apps.youtube.music": "Musique & audio",
    "com.apple.android.music": "Musique & audio",
    "com.amazon.mp3": "Musique & audio",
    "com.soundcloud.android": "Musique & audio",
    "com.shazam.android": "Musique & audio",
    "com.aspiro.tidal": "Musique & audio",
    "com.audible.application": "Musique & audio",
    "fm.castbox.audiobook.radio.podcast": "Musique & audio",
    "radiofrance.android": "Musique & audio",
    # Films & séries
    "com.google.android.youtube": "Films & séries",
    "com.netflix.mediaclient": "Films & séries",
    "com.disney.disneyplus": "Films & séries",
    "com.amazon.avod.thirdpartyclient": "Films & séries",
    "com.canal.android.canal": "Films & séries",
    "fr.francetv.pluzz": "Films & séries",
    "fr.m6.m6replay": "Films & séries",
    "fr.tf1.mytf1": "Films & séries",
    "com.arte.tv.android": "Films & séries",
    "tv.twitch.android.app": "Films & séries",
    "com.hbo.hbonow": "Films & séries",
    "com.wbd.stream": "Films & séries",
    "com.plexapp.android": "Films & séries",
    "org.videolan.vlc": "Films & séries",
    # Actualités & lecture
    "com.google.android.apps.magazines": "Actualités & lecture",
    "fr.lemonde.android": "Actualités & lecture",
    "com.lefigaro.android": "Actualités & lecture",
    "com.francetvinfo.android": "Actualités & lecture",
    "com.amazon.kindle": "Actualités & lecture",
    "com.google.android.apps.books": "Actualités & lecture",
    "com.medium.reader": "Actualités & lecture",
    "com.feedly": "Actualités & lecture",
    # Transports & cartes
    "com.google.android.apps.maps": "Transports & cartes",
    "com.waze": "Transports & cartes",
    "com.ubercab": "Transports & cartes",
    "com.ubercab.eats": "Shopping & repas",
    "com.citymapper.app.release": "Transports & cartes",
    "com.bolt.client": "Transports & cartes",
    "com.heetch": "Transports & cartes",
    "com.sncf.fusion": "Transports & cartes",
    "com.vsct.vsc.mobile.horaireetresa.android": "Transports & cartes",
    "com.comuto": "Transports & cartes",
    "fr.ratp.bonjourratp": "Transports & cartes",
    "com.lime.android": "Transports & cartes",
    # Voyages
    "com.airbnb.android": "Voyages",
    "com.booking": "Voyages",
    "com.tripadvisor.tripadvisor": "Voyages",
    "com.expedia.bookings": "Voyages",
    "com.airfrance.android.dinamoprd": "Voyages",
    "com.google.android.apps.travel.onthego": "Voyages",
    # Shopping & repas
    "com.amazon.mShop.android.shopping": "Shopping & repas",
    "com.ebay.mobile": "Shopping & repas",
    "fr.leboncoin": "Shopping & repas",
    "fr.vinted": "Shopping & repas",
    "com.vinted": "Shopping & repas",
    "com.alibaba.aliexpresshd": "Shopping & repas",
    "com.einnovation.temu": "Shopping & repas",
    "com.zzkko": "Shopping & repas",
    "com.deliveroo.orderapp": "Shopping & repas",
    "com.mcdonalds.mobileapp": "Shopping & repas",
    "com.fnac.android": "Shopping & repas",
    "com.cdiscount.mobile": "Shopping & repas",
    "com.toogoodtogo.app": "Shopping & repas",
    "com.carrefour.fid.android": "Shopping & repas",
    "com.google.android.apps.walletnfcrel": "Finances",
    # Finances
    "com.paypal.android.p2pmobile": "Finances",
    "com.revolut.revolut": "Finances",
    "de.number26.android": "Finances",
    "com.lydia": "Finances",
    "com.boursorama.android.clients": "Finances",
    "fr.creditagricole.androidapp": "Finances",
    "com.caisseepargne.android.mobilebanking": "Finances",
    "net.bnpparibas.mescomptes": "Finances",
    "mobi.societegenerale.mobile.lappli": "Finances",
    "fr.lcl.android.customerarea": "Finances",
    "com.cic_prod.bad": "Finances",
    "com.fortuneo.android": "Finances",
    "fr.banquepopulaire.cyberplus": "Finances",
    "com.coinbase.android": "Finances",
    "com.binance.dev": "Finances",
    "fr.gouv.finances.smartphone.android": "Finances",
    # Santé & sport
    "com.google.android.apps.fitness": "Santé & sport",
    "com.sec.android.app.shealth": "Santé & sport",
    "com.strava": "Santé & sport",
    "com.fitbit.FitbitMobile": "Santé & sport",
    "com.garmin.android.apps.connectmobile": "Santé & sport",
    "com.doctolib.android": "Santé & sport",
    "fr.cnamts.it.activity": "Santé & sport",
    "com.myfitnesspal.android": "Santé & sport",
    "com.calm.android": "Santé & sport",
    "com.getsomeheadspace.android": "Santé & sport",
    "com.decathlon.coach": "Santé & sport",
    # Bureau
    "com.google.android.apps.docs": "Bureau",
    "com.google.android.apps.docs.editors.docs": "Bureau",
    "com.google.android.apps.docs.editors.sheets": "Bureau",
    "com.google.android.apps.docs.editors.slides": "Bureau",
    "com.google.android.keep": "Bureau",
    "com.google.android.calendar": "Bureau",
    "com.samsung.android.calendar": "Bureau",
    "com.microsoft.office.officehubrow": "Bureau",
    "com.microsoft.office.word": "Bureau",
    "com.microsoft.office.excel": "Bureau",
    "com.microsoft.office.powerpoint": "Bureau",
    "com.microsoft.office.onenote": "Bureau",
    "com.microsoft.skydrive": "Bureau",
    "com.microsoft.todos": "Bureau",
    "com.dropbox.android": "Bureau",
    "com.evernote": "Bureau",
    "notion.id": "Bureau",
    "com.todoist": "Bureau",
    "com.adobe.reader": "Bureau",
    "com.anthropic.claude": "Bureau",
    "com.openai.chatgpt": "Bureau",
    "com.google.android.apps.bard": "Bureau",
    # Outils
    "com.android.settings": "Outils",
    "com.android.chrome": "Outils",
    "org.mozilla.firefox": "Outils",
    "com.brave.browser": "Outils",
    "com.opera.browser": "Outils",
    "com.microsoft.emmx": "Outils",
    "com.sec.android.app.sbrowser": "Outils",
    "com.google.android.deskclock": "Outils",
    "com.sec.android.app.clockpackage": "Outils",
    "com.google.android.calculator": "Outils",
    "com.sec.android.app.popupcalculator": "Outils",
    "com.google.android.apps.nbu.files": "Outils",
    "com.sec.android.app.myfiles": "Outils",
    "com.google.android.contacts": "Outils",
    "com.samsung.android.app.contacts": "Outils",
    "com.google.android.dialer": "Outils",
    "com.samsung.android.dialer": "Outils",
    "com.android.vending": "Outils",
    "com.google.android.googlequicksearchbox": "Outils",
    "com.google.android.apps.translate": "Outils",
    "com.google.android.apps.recorder": "Outils",
    "com.google.android.apps.authenticator2": "Outils",
    "com.bitwarden.android": "Outils",
    "com.x8bit.bitwarden": "Outils",
    "com.lastpass.lpandroid": "Outils",
    "com.duolingo": "Outils",
    "com.weather.Weather": "Outils",
    "com.sec.android.app.voicenote": "Outils",
    "com.samsung.android.app.notes": "Bureau",
    "com.google.android.apps.youtube.kids": "Films & séries",
    "fr.gouv.android.stopcovid": "Santé & sport",
    "fr.ameli.mobile": "Santé & sport",
}

# Si le paquet n'est pas connu : mots-clés cherchés dans le nom du paquet,
# dans l'ordre (le premier qui correspond l'emporte).
MOTS_CLES = [
    ("game|games|supercell|king\\.|rovio|gameloft|zynga|miniclip|playrix|"
     "mojang|ea\\.|netmarble|nintendo|ubisoft|voodoo|unity|activision|"
     "chess|puzzle|solitaire|sudoku", "Jeux"),
    ("bank|banque|banca|finance|wallet|pay|crypto|bourse|money", "Finances"),
    ("camera|photo|gallery|video\\.edit|selfie|cam\\b", "Photo & vidéo"),
    ("music|radio|podcast|audio|fm\\b", "Musique & audio"),
    ("tv|movie|stream|replay|vod", "Films & séries"),
    ("news|journal|press|actu|magazine|reader|book", "Actualités & lecture"),
    ("map|navig|transit|metro|taxi|ride|train|sncf|bus|bike|scooter",
     "Transports & cartes"),
    ("travel|hotel|flight|airline|trip|voyage", "Voyages"),
    ("shop|store|market|deliver|food|eat|resto|pizza|drive", "Shopping & repas"),
    ("health|sante|fitness|sport|run|workout|medit|doctor|pharma",
     "Santé & sport"),
    ("chat|messag|mail|sms|talk|meet|call", "Messagerie"),
    ("office|docs|note|task|todo|calendar|pdf|scan|drive|cloud", "Bureau"),
    ("social", "Réseaux sociaux"),
    ("settings|clock|calc|file|browser|contacts|dialer|weather|vpn|"
     "password|translat|keyboard|launcher|android\\.|samsung|miui|xiaomi|"
     "huawei|oneplus|coloros|oppo|motorola", "Outils"),
]
MOTS_CLES = [(re.compile(m), c) for m, c in MOTS_CLES]


def categorie(paquet, perso=None):
    """Renvoie la catégorie d'une application à partir de son nom de paquet."""
    if perso and paquet in perso:
        return perso[paquet]
    if paquet in PAQUETS:
        return PAQUETS[paquet]
    if paquet.startswith("com.google.android.apps."):
        return "Outils"
    bas = paquet.lower()
    for motif, cat in MOTS_CLES:
        if motif.search(bas):
            return cat
    return AUTRES


# --- Accès au téléphone ------------------------------------------------------

class Erreur(Exception):
    pass


class Telephone:
    def __init__(self, serie=None):
        if not shutil.which("adb"):
            raise Erreur("adb est introuvable. Installe Android Platform "
                         "Tools (voir README).")
        out = self._run(["adb", "devices"])
        prets = [l.split()[0] for l in out.splitlines()[1:]
                 if l.strip().endswith("device")]
        if serie:
            if serie not in prets:
                raise Erreur(f"Téléphone {serie} introuvable ou non autorisé.")
        elif not prets:
            raise Erreur("Aucun Android prêt. Branche-le, active le débogage "
                         "USB et accepte l'autorisation sur le téléphone.")
        elif len(prets) > 1:
            raise Erreur("Plusieurs téléphones branchés : choisis-en un avec "
                         "--serie (" + ", ".join(prets) + ").")
        self.serie = serie or prets[0]

    @staticmethod
    def _run(cmd, check=True):
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if check and out.returncode != 0:
            raise Erreur(f"Échec de « {' '.join(cmd)} » : "
                         f"{(out.stderr or out.stdout).strip()}")
        return out.stdout

    def adb(self, *args, check=True):
        return self._run(["adb", "-s", self.serie, *args], check=check)

    def shell(self, cmd, check=True):
        return self.adb("shell", cmd, check=check)

    def su(self, cmd, check=True):
        return self.shell("su -c " + shlex.quote(cmd), check=check)

    def a_root(self):
        try:
            return "uid=0" in self.su("id", check=False)
        except (Erreur, subprocess.TimeoutExpired):
            return False

    def applications(self):
        """Renvoie {paquet: composant} des applications lançables."""
        out = self.shell("cmd package query-activities --brief "
                         "-a android.intent.action.MAIN "
                         "-c android.intent.category.LAUNCHER", check=False)
        apps = {}
        for ligne in out.splitlines():
            m = re.match(r"^\s*([\w.]+)/([\w.$]+)\s*$", ligne)
            if m and m.group(1) not in apps:
                cls = m.group(2)
                if cls.startswith("."):
                    cls = m.group(1) + cls
                apps[m.group(1)] = f"{m.group(1)}/{cls}"
        if not apps:  # vieux Android : pas de query-activities
            out = self.shell("pm list packages -3")
            for ligne in out.splitlines():
                if ligne.startswith("package:"):
                    apps[ligne[8:].strip()] = None
        return apps

    def launcher(self):
        out = self.shell("cmd package resolve-activity --brief "
                         "-a android.intent.action.MAIN "
                         "-c android.intent.category.HOME", check=False)
        for ligne in reversed(out.splitlines()):
            if "/" in ligne:
                return ligne.strip().split("/")[0]
        raise Erreur("Launcher introuvable : précise-le avec --launcher.")

    def base_launcher(self, paquet):
        dossier = f"/data/data/{paquet}/databases"
        out = self.su(f"ls -t {dossier}", check=False)
        for nom in out.split():
            if re.fullmatch(r"launcher[\w.-]*\.db", nom):
                return f"{dossier}/{nom}"
        raise Erreur(f"Aucune base launcher*.db dans {dossier}. Ce launcher "
                     "n'est sans doute pas compatible (voir README).")

    def tirer_base(self, chemin, local):
        """Copie la base (avec son journal WAL) sur l'ordinateur."""
        tmp = "/data/local/tmp/ranger_apps"
        self.su(f"rm -rf {tmp}; mkdir -p {tmp}; "
                f"cp {chemin} {tmp}/l.db; "
                f"[ -f {chemin}-wal ] && cp {chemin}-wal {tmp}/l.db-wal; "
                f"chmod -R 755 {tmp}; true")
        self.adb("pull", f"{tmp}/l.db", local)
        if "l.db-wal" in self.shell(f"ls {tmp}", check=False):
            self.adb("pull", f"{tmp}/l.db-wal", local + "-wal")
        self.su(f"rm -rf {tmp}", check=False)
        # Ouvrir la base y intègre le journal WAL ; on repasse en mode simple.
        con = sqlite3.connect(local)
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        con.execute("PRAGMA journal_mode=DELETE")
        con.close()
        for ext in ("-wal", "-shm"):
            if os.path.exists(local + ext):
                os.remove(local + ext)

    def pousser_base(self, local, chemin, launcher):
        """Remplace la base sur le téléphone et redémarre le launcher."""
        tmp = "/data/local/tmp/ranger_apps.db"
        self.adb("push", local, tmp)
        proprio = self.su(f"stat -c %u:%g {chemin}").strip()
        neuf = chemin + ".ranger"
        # Tout en une commande : la base est remplacée par un renommage
        # (atomique), puis le launcher est arrêté pour relire la nouvelle.
        self.su(f"cp {tmp} {neuf} && chown {proprio} {neuf} && "
                f"chmod 660 {neuf} && "
                f"am force-stop {launcher} && mv {neuf} {chemin} && "
                f"rm -f {chemin}-wal {chemin}-shm {chemin}-journal && "
                f"(restorecon {chemin} 2>/dev/null; true) && "
                f"am force-stop {launcher} && rm -f {tmp}")


# --- Réorganisation de la base du launcher ----------------------------------

BUREAU, DOCK = -100, -101
APP, DOSSIER = 0, 2
RE_COMPOSANT = re.compile(r"component=([^/;]+)/([^;]+)")


def taille_grille(con, nom_base, imposee=None):
    """Nombre de colonnes et de lignes de l'écran d'accueil."""
    if imposee:
        return imposee
    m = re.search(r"_(\d+)_by_(\d+)", nom_base)
    if m:
        return int(m.group(1)), int(m.group(2))
    cols, lignes = con.execute(
        "SELECT MAX(cellX + spanX), MAX(cellY + spanY) FROM favorites "
        "WHERE container = ?", (BUREAU,)).fetchone()
    return max(cols or 0, 4), max(lignes or 0, 4)


def reorganiser(con, grille, cat_de, apps_en_plus=None):
    """Range les apps du bureau dans des dossiers par catégorie.

    cat_de : fonction paquet -> catégorie.
    apps_en_plus : {paquet: composant} à ajouter s'ils ne sont nulle part.
    Renvoie {catégorie: [titres]} pour l'affichage.
    """
    con.row_factory = sqlite3.Row
    colonnes = {r[1] for r in con.execute("PRAGMA table_info(favorites)")}
    if not {"_id", "container", "screen", "cellX", "cellY", "itemType",
            "intent"} <= colonnes:
        raise Erreur("Table favorites inattendue : launcher non compatible.")
    lignes = [dict(r) for r in con.execute("SELECT * FROM favorites")]

    dossiers = {r["_id"] for r in lignes
                if r["container"] == BUREAU and r["itemType"] == DOSSIER}
    a_ranger = [r for r in lignes
                if (r["container"] == BUREAU and r["itemType"] == APP)
                or r["container"] in dossiers]
    restent = [r for r in lignes if r["container"] == BUREAU
               and r["_id"] not in dossiers and r not in a_ranger]

    profil = next((r["profileId"] for r in lignes
                   if r["itemType"] == APP and "profileId" in colonnes), 0)
    prochain_id = max((r["_id"] for r in lignes), default=0) + 1
    maintenant = int(time.time() * 1000)

    # Applications absentes de l'écran d'accueil (option --toutes).
    presents = set()
    for r in lignes:
        m = RE_COMPOSANT.search(r["intent"] or "")
        if m:
            presents.add(m.group(1))
    nouvelles = []
    for paquet, comp in sorted((apps_en_plus or {}).items()):
        if comp and paquet not in presents:
            intent = ("#Intent;action=android.intent.action.MAIN;"
                      "category=android.intent.category.LAUNCHER;"
                      "launchFlags=0x10200000;"
                      f"component={comp};end")
            nouvelles.append({"_id": prochain_id, "title": paquet,
                              "intent": intent, "itemType": APP})
            prochain_id += 1

    # Regroupement par catégorie.
    groupes = {}
    for r in a_ranger + nouvelles:
        m = RE_COMPOSANT.search(r.get("intent") or "")
        cat = cat_de(m.group(1)) if m and r["itemType"] == APP else AUTRES
        groupes.setdefault(cat, []).append(r)
    for items in groupes.values():
        items.sort(key=lambda r: (r.get("title") or "").lower())
    ordre = sorted(groupes, key=lambda c: (c == AUTRES, c.lower()))

    # Cases déjà prises par les widgets et raccourcis qu'on ne bouge pas.
    cols, nb_lignes = grille
    prises = set()
    for r in restent:
        for dx in range(r.get("spanX") or 1):
            for dy in range(r.get("spanY") or 1):
                prises.add((r["screen"], r["cellX"] + dx, r["cellY"] + dy))
    ecrans = sorted({r["screen"] for r in restent + a_ranger
                     if r["container"] == BUREAU}) or [0]

    def cases_libres():
        ecran = ecrans[0]
        while True:
            for y in range(nb_lignes):
                for x in range(cols):
                    if (ecran, x, y) not in prises:
                        yield ecran, x, y
            ecran += 1

    libres = cases_libres()
    ecrans_utilises = set()

    def ecrire(r, valeurs, inserer=False):
        valeurs = {k: v for k, v in valeurs.items() if k in colonnes}
        if "modified" in colonnes:
            valeurs["modified"] = maintenant
        if inserer:
            ks = list(valeurs)
            con.execute(f"INSERT INTO favorites ({', '.join(ks)}) VALUES "
                        f"({', '.join('?' * len(ks))})",
                        [valeurs[k] for k in ks])
        else:
            ks = list(valeurs)
            con.execute(f"UPDATE favorites SET "
                        f"{', '.join(k + ' = ?' for k in ks)} WHERE _id = ?",
                        [valeurs[k] for k in ks] + [r["_id"]])

    with con:
        con.execute("DELETE FROM favorites WHERE _id IN (%s)"
                    % ",".join("?" * len(dossiers)), list(dossiers))
        for cat in ordre:
            items = groupes[cat]
            ecran, x, y = next(libres)
            ecrans_utilises.add(ecran)
            if len(items) == 1:  # pas de dossier pour une seule app
                r = items[0]
                ecrire(r, {**r, "container": BUREAU, "screen": ecran,
                           "cellX": x, "cellY": y, "spanX": 1, "spanY": 1,
                           "rank": 0, "profileId": r.get("profileId", profil)},
                       inserer=r in nouvelles)
                continue
            id_dossier = prochain_id
            prochain_id += 1
            ecrire(None, {"_id": id_dossier, "title": cat,
                          "container": BUREAU, "screen": ecran,
                          "cellX": x, "cellY": y, "spanX": 1, "spanY": 1,
                          "itemType": DOSSIER, "rank": 0,
                          "profileId": profil, "options": 0}, inserer=True)
            for rang, r in enumerate(items):
                ecrire(r, {**r, "container": id_dossier, "screen": 0,
                           "cellX": rang % 4, "cellY": rang // 4,
                           "spanX": 1, "spanY": 1, "rank": rang,
                           "profileId": r.get("profileId", profil)},
                       inserer=r in nouvelles)

        # Anciens launchers : les écrans sont listés dans une table à part.
        table = con.execute("SELECT name FROM sqlite_master WHERE "
                            "name = 'workspaceScreens'").fetchone()
        if table:
            connus = {r[0] for r in con.execute(
                "SELECT _id FROM workspaceScreens")}
            rang_max = con.execute("SELECT COALESCE(MAX(screenRank), -1) "
                                   "FROM workspaceScreens").fetchone()[0]
            for e in sorted(ecrans_utilises - connus):
                rang_max += 1
                con.execute("INSERT INTO workspaceScreens (_id, screenRank) "
                            "VALUES (?, ?)", (e, rang_max))

    return {cat: [r.get("title") or "?" for r in groupes[cat]]
            for cat in ordre}


# --- Programme principal -----------------------------------------------------

def afficher(groupes):
    for cat, titres in groupes.items():
        dossier = "📁 " if len(titres) > 1 else "   "
        print(f"{dossier}{cat} ({len(titres)})")
        for t in titres:
            print(f"      - {t}")


def charger_perso(chemin):
    if not chemin:
        return {}
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


def main():
    p = argparse.ArgumentParser(
        description="Range les applications d'un Android dans des dossiers "
                    "par catégorie.")
    p.add_argument("--appliquer", action="store_true",
                   help="modifie l'écran d'accueil (root nécessaire)")
    p.add_argument("--toutes", action="store_true",
                   help="avec --appliquer, ajoute aussi les apps qui ne sont "
                        "que dans le tiroir d'applications")
    p.add_argument("--restaurer", metavar="FICHIER",
                   help="remet une disposition sauvegardée")
    p.add_argument("--categories", metavar="JSON",
                   help="fichier {paquet: catégorie} pour corriger le "
                        "classement")
    p.add_argument("--grille", metavar="CxL",
                   help="taille de la grille, ex. 4x5 (sinon devinée)")
    p.add_argument("--serie", help="numéro de série du téléphone (adb)")
    p.add_argument("--launcher", help="paquet du launcher (sinon détecté)")
    args = p.parse_args()

    try:
        perso = charger_perso(args.categories)
        grille = None
        if args.grille:
            m = re.fullmatch(r"(\d+)[x×](\d+)", args.grille)
            if not m:
                raise Erreur("--grille attend un format comme 4x5.")
            grille = int(m.group(1)), int(m.group(2))

        tel = Telephone(args.serie)

        if not args.appliquer and not args.restaurer:
            apps = tel.applications()
            groupes = {}
            for paquet in sorted(apps):
                groupes.setdefault(categorie(paquet, perso), []).append(paquet)
            groupes = {c: groupes[c] for c in
                       sorted(groupes, key=lambda c: (c == AUTRES, c.lower()))}
            print(f"Aperçu : {len(apps)} applications sur {tel.serie}\n")
            afficher(groupes)
            print("\nRien n'a été modifié. Pour ranger l'écran d'accueil : "
                  "--appliquer (root nécessaire).")
            if not tel.a_root():
                print("Ce téléphone n'est pas rooté : range les dossiers à la "
                      "main en suivant cette liste (appui long sur une icône, "
                      "puis glisse-la sur une autre pour créer un dossier).")
            return 0

        if not tel.a_root():
            raise Erreur("Il faut un téléphone rooté (su) pour modifier "
                         "l'écran d'accueil. Sans root, lance le script sans "
                         "option pour avoir le plan de rangement.")
        launcher = args.launcher or tel.launcher()
        chemin = tel.base_launcher(launcher)
        print(f"Launcher : {launcher}\nBase     : {chemin}")

        if args.restaurer:
            tel.pousser_base(args.restaurer, chemin, launcher)
            print("Disposition restaurée.")
            return 0

        os.makedirs("sauvegardes", exist_ok=True)
        date = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        sauvegarde = os.path.join("sauvegardes", f"launcher-{date}.db")
        tel.tirer_base(chemin, sauvegarde)
        print(f"Sauvegarde : {sauvegarde}\n")

        with tempfile.TemporaryDirectory() as tmp:
            travail = os.path.join(tmp, "launcher.db")
            shutil.copy(sauvegarde, travail)
            con = sqlite3.connect(travail)
            taille = taille_grille(con, os.path.basename(chemin), grille)
            apps = tel.applications() if args.toutes else None
            groupes = reorganiser(con, taille, lambda pq: categorie(pq, perso),
                                  apps)
            con.close()
            afficher(groupes)
            tel.pousser_base(travail, chemin, launcher)

        print("\nÉcran d'accueil rangé. Pour revenir en arrière :\n"
              f"  python3 ranger_apps.py --restaurer {sauvegarde}")
        return 0
    except Erreur as e:
        print(f"Erreur : {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
