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
