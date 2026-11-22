# hifiscan

## `detect_phone.py` — détecter un téléphone branché

Script Python 3 (aucune dépendance) pour Linux, macOS et Windows.

```bash
python3 detect_phone.py          # rapport lisible
python3 detect_phone.py --json   # sortie JSON
```

Le script combine plusieurs méthodes et ignore celles dont l'outil est absent :

| Méthode | Ce qu'elle donne | Prérequis |
|---|---|---|
| Énumération USB du système | Marque, produit, ID USB, n° de série | Aucun |
| `adb` | Modèle, marque, version Android | Débogage USB activé + [platform-tools](https://developer.android.com/tools/releases/platform-tools) |
| `fastboot` | Téléphone Android en mode bootloader | platform-tools |
| `idevice_id` / `ideviceinfo` | Nom, modèle, version iOS | [libimobiledevice](https://libimobiledevice.org/) + « Se fier à cet ordinateur » |

Code de sortie : `0` si un téléphone est trouvé, `1` sinon.
