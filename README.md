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

## style_chantant.py — accord « chantant » pour PianoMeter

Calcule une courbe d'accord **chantante** pour les 88 touches : les aigus sont plus étirés qu'un accord standard (≈ +3 c au La5, +14 c au La6, +34 c au La7, +41 c au Do8), ce qui les rend brillants et fait ressortir la mélodie. Les basses sont abaissées modérément (≈ -4 c au La2, -18 c au La0) pour rester rondes.

```bash
python3 style_chantant.py                  # tableau : touche, note, écart en cents, fréquence
python3 style_chantant.py --intensite 1.2  # encore plus brillant (0.8 = plus sage)
python3 style_chantant.py --la 442         # diapason à 442 Hz
python3 style_chantant.py --csv > style_chantant.csv
```

`style_chantant.csv` contient la courbe par défaut (La4 = 440 Hz).

**Dans PianoMeter** : si l'appli permet un décalage personnalisé par note, saisis la colonne « écart » note par note. Sinon, augmente le réglage d'étirement des aigus et vérifie au fil de l'accord que l'écart affiché pour chaque note s'approche de celui du tableau. Ces valeurs sont un point de départ : le meilleur étirement dépend de l'inharmonicité de ton piano, que l'appli mesure. Fais toujours confiance à ton oreille sur les octaves et les doubles octaves.
