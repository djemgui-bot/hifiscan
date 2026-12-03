# hifiscan

## PianoTuner — accordeur de piano professionnel

Logiciel d'accord de piano de niveau professionnel, dans l'esprit des accordeurs
électroniques haut de gamme : il **mesure l'inharmonicité** des cordes du piano,
en déduit un **accord étiré calculé sur mesure** pour les 88 notes, puis guide
l'accord note par note avec un **stroboscope** au centième de cent.

![Écran d'accord](docs/accord.png)
![Courbe d'accord](docs/courbe.png)

### Fonctions

| Domaine | Ce que fait le logiciel |
|---|---|
| **Mesure** | Analyse jusqu'à 16 partiels par note, ajuste f0 et le coefficient d'inharmonicité B (`f_n = n·f0·√(1+B·n²)`) avec rejet des valeurs aberrantes ; indice de qualité. Assistant de mesure sur les notes conseillées (C2, C3, C4, C5, C6, C7). |
| **Modèle** | Extrapole B à tout le clavier (droites grave / aigu en log B), ajusté à vos mesures pondérées par leur qualité. |
| **Calcul de l'accord** | La3/A4 au diapason choisi, octave de tempérament La2–La3 en octave 4:2, puis extension note par note : octaves 2q:q réglables continûment par registre (8:4, 6:3 dans les graves ; 4:2 au médium ; 2:1 en haut), doubles octaves 4:1, douzièmes 3:1, étirement libre grave / aigu, retouches note par note. |
| **Tempéraments** | Égal, Werckmeister III, Kirnberger III, Vallotti, Young II, Kellner, mésotoniques 1/4 et 1/6 de comma, pythagoricien, sur n'importe quelle tonique. Ils sont calculés à partir de la répartition du comma sur les quintes. |
| **Accord** | Stroboscope à 3 bandes (partiels n, 2n, 3n), aiguille, écart en cents, choix du partiel (élevé dans les graves par défaut), **changement de note automatique**, validation automatique des notes justes, état de chaque note sur le clavier. |
| **Montée de diapason** | Relevé rapide de l'écart de chaque note, puis surtension automatique (pourcentage réglable grave / médium / aigu, plafond en cents). |
| **Vérification à l'oreille** | Table des battements calculés (tierces, quartes, quintes, sixtes, octaves 2:1 / 4:2 / 6:3, dixièmes, douzièmes, doubles octaves). |
| **Fiches** | Une fiche `.ptune` (JSON) par piano : marque, modèle, n° de série, lieu, mesures, réglages, résultats et historique des séances ; export CSV de la table d'accord. |
| **Démonstration** | Un piano virtuel désaccordé, avec une inharmonicité « réelle » cachée, pour s'entraîner ou tester sans micro (boutons de cheville virtuelle). |

Précision vérifiée par les tests : lecture des partiels à mieux que 0,01 cent sur
signal propre, B retrouvé à moins de 3 %.

### Démarrage rapide (Linux)

```bash
bash lancer.sh --demo   # piano virtuel, sans micro
bash lancer.sh          # avec le micro
```

La première fois, le script installe tout seul ce qu'il faut.

### Installation

```bash
pip install -e .              # numpy, PySide6, sounddevice
# Linux : la bibliothèque PortAudio est nécessaire pour le micro
sudo apt install libportaudio2
```

### Utilisation

```bash
pianotuner                    # interface graphique (micro)
pianotuner gui --demo         # avec le piano virtuel
pianotuner gui mon_piano.ptune

pianotuner analyze note.wav --key C3        # mesurer une note enregistrée
pianotuner curve --b C4=0.00038 --b C6=0.0026 --temperament vallotti
pianotuner curve --tuning mon_piano.ptune --csv table.csv
pianotuner temperaments
pianotuner synth test.wav --key A0 --detune -12   # générer une note de test
pianotuner devices                          # lister les entrées audio
```

Sans installation : `python3 -m pianotuner …`. Ajoutez `--notation latin` pour
la notation française (La3 = A4).

**Déroulement d'une séance**

1. *Fiche piano* : renseignez le piano (ou ouvrez sa fiche existante).
2. *Inharmonicité* : lancez l'assistant et jouez fort chaque note demandée. La
   courbe d'accord est recalculée après chaque mesure.
3. *Courbe d'accord* : choisissez le diapason, le tempérament et l'étirement par
   registre ; le graphique et la table des battements se mettent à jour.
4. *Montée de diapason* (si le piano est très bas) : faites le relevé, puis
   activez la surtension pour un premier passage.
5. *Accord* : jouez les notes. Le changement de note est automatique et une note
   est validée dès qu'elle reste dans la tolérance.

**Raccourcis** : ← / → note, Pg↑ / Pg↓ octave, ↑ / ↓ partiel, M mesurer,
A changement de note automatique, Échap annuler la mesure.

### Architecture

| Module | Rôle |
|---|---|
| `pianotuner/dsp.py` | Spectre à forte complétion de zéros, maximum de DTFT raffiné, démodulation de phase (stroboscope) |
| `pianotuner/inharmonicity.py` | Mesure d'une note, ajustement (f0, B), modèle B(touche) |
| `pianotuner/curve.py` | Calcul de l'accord étiré |
| `pianotuner/temperaments.py` | Tempéraments historiques |
| `pianotuner/engine.py` | Analyse temps réel : tampon circulaire, attaque, détection de note, capture de mesure |
| `pianotuner/session.py` | Fiche piano, montée de diapason, export |
| `pianotuner/gui/` | Interface PySide6 (stroboscope, aiguille, clavier, graphiques) |
| `pianotuner/audio.py`, `synth.py` | Micro, piano virtuel |

Tests : `pip install -e .[test] && pytest`.

## detect_phone.py

Ce script détecte les téléphones Android et iPhone branchés en USB. Il fonctionne sous Linux, macOS et Windows et n'a besoin que de Python 3.8 ou plus récent.

```bash
python3 detect_phone.py          # affichage lisible
python3 detect_phone.py --json   # sortie JSON (code retour 1 si aucun téléphone)
```

Sans rien installer, le script repère la **marque** du téléphone grâce à son identifiant USB. Pour avoir le **modèle exact** et la version du système, il faut un outil en plus :

| Téléphone | Outil | Installation |
|-----------|-------|--------------|
| Android | `adb` | macOS : `brew install android-platform-tools` · Linux : `sudo apt install adb` · Windows : [Platform Tools](https://developer.android.com/tools/releases/platform-tools) |
| iPhone / iPad | `libimobiledevice` | macOS : `brew install libimobiledevice` · Linux : `sudo apt install libimobiledevice-utils` |

- **Android** : active le *débogage USB* (Options pour les développeurs), puis accepte l'autorisation qui s'affiche sur le téléphone.
- **iPhone** : déverrouille-le et touche « Faire confiance ».
