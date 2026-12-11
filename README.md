# hifiscan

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

## accordeur/ — Diapason, accordeur de piano

Une application web à installer sur le téléphone (PWA), qui marche aussi hors ligne. Elle mesure la note au stroboscope, en suivant la phase du partiel visé.

- **Stroboscope** à trois rangées. Les bandes défilent vers la droite si la note est trop haute, vers la gauche si elle est trop basse. Il y a aussi l'écart en cents et une aiguille.
- **Mode auto**, qui reconnaît la note jouée, et **mode manuel** : on choisit la note sur le clavier de 88 touches ou avec ◀ ▶.
- **Étirement** (*stretch*) : préréglages « léger », « piano à queue » et « piano droit », ou courbe personnalisée (grave et aigu).
- **Tempéraments** : égal, Werckmeister III, Kirnberger III, Vallotti, mésotonique ¼ de comma.
- **Partiel mesuré** : automatique (3 dans le grave, 2 dans le médium-grave, 1 au-dessus) ou forcé.
- **Relevé et surtension** pour remonter un piano très bas. Le bouton « Noter » enregistre l'écart de chaque note, et la surtension vise au-delà de la note juste pour compenser la détente du cadre.
- Diapason réglable, notation Do Ré Mi (La3 = 440) ou C D E (A4 = 440), son de référence, écran qui reste allumé pendant l'écoute.

Le micro ne marche que sur une page `https://`. Pour la mettre sur le téléphone :

1. Activer GitHub Pages pour ce dépôt (Settings → Pages), puis ouvrir `https://<compte>.github.io/hifiscan/accordeur/` sur le téléphone.
2. Ajouter la page à l'écran d'accueil. Sur Android avec Chrome : menu ⋮ → « Installer l'application ». Sur iPhone avec Safari : Partager → « Sur l'écran d'accueil ».

Pour l'essayer sur un ordinateur : `cd accordeur && python3 -m http.server`, puis ouvrir http://localhost:8000.
