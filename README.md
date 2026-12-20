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

## ranger_apps.py

Ce script range les applications de l'écran d'accueil d'un **Android** dans des dossiers par catégorie : Réseaux sociaux, Messagerie, Photo & vidéo, Musique & audio, Films & séries, Jeux, Finances, Bureau, Outils, etc. Il lui faut `adb` (voir plus haut) et un téléphone branché avec le débogage USB activé.

```bash
python3 ranger_apps.py                       # aperçu : classe les apps, ne modifie rien
python3 ranger_apps.py --appliquer           # range l'écran d'accueil (root nécessaire)
python3 ranger_apps.py --appliquer --toutes  # y ajoute aussi les apps qui ne sont que dans le tiroir
python3 ranger_apps.py --restaurer sauvegardes/launcher-AAAAMMJJ-HHMMSS.db
```

- **Sans root**, Android ne laisse aucun programme modifier l'écran d'accueil. L'aperçu donne alors le plan de rangement à suivre à la main.
- **Avec root**, le script réécrit la base du launcher (Launcher3, Pixel Launcher et launchers qui en dérivent ; les autres, comme celui de Samsung, peuvent ne pas fonctionner). La disposition actuelle est d'abord sauvegardée dans `sauvegardes/`, et `--restaurer` permet de revenir en arrière.
- Le dock, les widgets et les raccourcis ne bougent pas. Une catégorie qui ne contient qu'une seule app n'a pas de dossier.
- Pour corriger un classement, crée un fichier JSON `{"com.exemple.app": "Outils"}` et passe-le avec `--categories fichier.json`. Le nom de paquet d'une app apparaît dans l'aperçu.
- Si la grille est mal devinée, précise-la : `--grille 4x5`.
