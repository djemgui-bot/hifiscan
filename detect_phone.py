#!/usr/bin/env python3
"""Détecte les téléphones branchés à l'ordinateur (Android et iPhone).

Trois méthodes, de la plus précise à la plus simple :
  1. Android : `adb` (Android Platform Tools) donne la marque, le modèle et la
     version d'Android. Le débogage USB doit être activé sur le téléphone.
  2. iPhone/iPad : `idevice_id` et `ideviceinfo` (libimobiledevice) donnent le
     nom, le modèle et la version d'iOS. Le téléphone doit faire confiance à
     l'ordinateur.
  3. Scan USB : repère les fabricants de téléphones connus à partir de
     l'identifiant USB (VID). Marche sans aucun outil à installer, mais donne
     seulement la marque.

Fonctionne sous Linux, macOS et Windows, avec Python 3.8+ et sa seule
bibliothèque standard.

Usage :
    python3 detect_phone.py          # affichage lisible
    python3 detect_phone.py --json   # sortie JSON
"""

import argparse
import glob
import json
import os
import platform
import shutil
import subprocess

# Identifiants USB (vendor ID) des principaux fabricants de téléphones.
PHONE_VENDORS = {
    "05ac": "Apple",
    "04e8": "Samsung",
    "18d1": "Google",
    "2717": "Xiaomi",
    "12d1": "Huawei",
    "2a70": "OnePlus",
    "22b8": "Motorola",
    "1004": "LG",
    "0fce": "Sony",
    "0bb4": "HTC",
    "22d9": "OPPO / Realme",
    "2d95": "Vivo",
    "0b05": "Asus",
    "2e04": "HMD (Nokia)",
    "19d2": "ZTE",
    "2ae5": "Fairphone",
    "0e8d": "MediaTek (téléphone générique)",
    "05c6": "Qualcomm (téléphone générique)",
}

# Apple fabrique aussi des claviers, souris, hubs… On ne garde que les
# appareils iOS : leurs product IDs sont dans cette plage, ou leur nom le dit.
APPLE_IOS_PID_RANGE = (0x1290, 0x12FF)
APPLE_IOS_NAMES = ("iphone", "ipad", "ipod")


def run(cmd, timeout=10):
    """Lance une commande et renvoie sa sortie, ou None si elle échoue."""
    try:
        out = subprocess.run(cmd, capture_output=True, text=True,
                             timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    return out.stdout


# --- 1. Android via adb -----------------------------------------------------

def detect_adb():
    if not shutil.which("adb"):
        return None  # outil absent
    out = run(["adb", "devices", "-l"])
    if out is None:
        return []
    phones = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        phone = {"type": "Android", "methode": "adb", "serie": serial,
                 "etat": state}
        if state == "device":
            for key, prop in (("marque", "ro.product.manufacturer"),
                              ("modele", "ro.product.model"),
                              ("version", "ro.build.version.release")):
                val = run(["adb", "-s", serial, "shell", "getprop", prop])
                if val and val.strip():
                    phone[key] = val.strip()
            if "version" in phone:
                phone["version"] = "Android " + phone["version"]
        elif state == "unauthorized":
            phone["conseil"] = ("Accepte l'autorisation de débogage USB "
                                "affichée sur le téléphone.")
        phones.append(phone)
    return phones


# --- 2. iPhone / iPad via libimobiledevice ---------------------------------

def detect_ios():
    if not shutil.which("idevice_id"):
        return None
    out = run(["idevice_id", "-l"])
    if out is None:
        return []
    phones = []
    for udid in (l.strip() for l in out.splitlines()):
        if not udid:
            continue
        phone = {"type": "iOS", "methode": "libimobiledevice", "serie": udid}
        if shutil.which("ideviceinfo"):
            for key, prop in (("nom", "DeviceName"),
                              ("modele", "ProductType"),
                              ("version", "ProductVersion")):
                val = run(["ideviceinfo", "-u", udid, "-k", prop])
                if val and val.strip():
                    phone[key] = val.strip()
            if "version" in phone:
                phone["version"] = "iOS " + phone["version"]
            if len(phone) == 3:
                phone["conseil"] = ("Déverrouille le téléphone et touche "
                                    "« Faire confiance ».")
        phone["marque"] = "Apple"
        phones.append(phone)
    return phones


# --- 3. Scan USB générique --------------------------------------------------

def usb_devices_linux():
    """Renvoie (vid, pid, nom) pour chaque appareil USB, via /sys."""
    devices = []
    for path in glob.glob("/sys/bus/usb/devices/*"):
        def read(name, base=path):
            try:
                with open(os.path.join(base, name)) as f:
                    return f.read().strip()
            except OSError:
                return ""
        vid = read("idVendor")
        if vid:
            name = " ".join(filter(None, (read("manufacturer"),
                                          read("product"))))
            devices.append((vid.lower(), read("idProduct").lower(), name,
                            read("serial")))
    return devices


def usb_devices_macos():
    out = run(["system_profiler", "SPUSBDataType", "-json"], timeout=30)
    if out is None:
        return []
    devices = []

    def walk(items):
        for item in items:
            vid = item.get("vendor_id", "")
            pid = item.get("product_id", "")
            # Formats possibles : "0x05ac" ou "0x05ac  (Apple Inc.)"
            vid = vid.split()[0].lower().replace("0x", "") if vid else ""
            pid = pid.split()[0].lower().replace("0x", "") if pid else ""
            if vid:
                devices.append((vid, pid, item.get("_name", ""),
                                item.get("serial_num", "")))
            walk(item.get("_items", []))

    try:
        data = json.loads(out)
    except ValueError:
        return []
    for key in data:
        walk(data[key])
    return devices


def usb_devices_windows():
    ps = ("Get-PnpDevice -PresentOnly | "
          "Where-Object { $_.InstanceId -match '^USB\\\\VID_' } | "
          "Select-Object InstanceId, FriendlyName | ConvertTo-Json")
    out = run(["powershell", "-NoProfile", "-Command", ps], timeout=30)
    if not out:
        return []
    try:
        data = json.loads(out)
    except ValueError:
        return []
    if isinstance(data, dict):
        data = [data]
    devices = []
    for item in data:
        inst = (item.get("InstanceId") or "").upper()
        # Exemple : USB\VID_04E8&PID_6860\R58M12345
        try:
            ids = inst.split("\\")[1]
            vid = ids.split("VID_")[1][:4].lower()
            pid = ids.split("PID_")[1][:4].lower()
        except IndexError:
            continue
        if "&MI_" in ids:  # sous-interface d'un appareil déjà listé
            continue
        serial = inst.split("\\")[2] if inst.count("\\") >= 2 else ""
        devices.append((vid, pid, item.get("FriendlyName") or "", serial))
    return devices


def detect_usb():
    system = platform.system()
    if system == "Linux":
        devices = usb_devices_linux()
    elif system == "Darwin":
        devices = usb_devices_macos()
    elif system == "Windows":
        devices = usb_devices_windows()
    else:
        return None

    phones, seen = [], set()
    for vid, pid, name, serial in devices:
        brand = PHONE_VENDORS.get(vid)
        if not brand:
            continue
        if vid == "05ac":
            try:
                pid_num = int(pid, 16)
            except ValueError:
                pid_num = 0
            in_range = APPLE_IOS_PID_RANGE[0] <= pid_num <= APPLE_IOS_PID_RANGE[1]
            if not in_range and not any(n in name.lower()
                                        for n in APPLE_IOS_NAMES):
                continue
        key = (vid, pid, serial)
        if key in seen:  # Windows liste parfois plusieurs interfaces
            continue
        seen.add(key)
        phones.append({"type": "USB", "methode": "scan USB", "marque": brand,
                       "nom": name, "usb_id": f"{vid}:{pid}",
                       "serie": serial})
    return phones


# --- Programme principal -----------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Détecte les téléphones branchés à l'ordinateur.")
    parser.add_argument("--json", action="store_true",
                        help="affiche le résultat en JSON")
    args = parser.parse_args()

    results = {"adb": detect_adb(), "ios": detect_ios(), "usb": detect_usb()}

    # Les téléphones déjà décrits par adb/libimobiledevice ne sont pas
    # répétés par le scan USB (on compare les numéros de série).
    precise = (results["adb"] or []) + (results["ios"] or [])
    known_serials = {p.get("serie", "").lower() for p in precise}
    usb_only = [p for p in (results["usb"] or [])
                if not p.get("serie") or p["serie"].lower() not in known_serials]
    phones = precise + usb_only

    if args.json:
        print(json.dumps({"telephones": phones,
                          "outils": {"adb": results["adb"] is not None,
                                     "libimobiledevice":
                                         results["ios"] is not None}},
                         ensure_ascii=False, indent=2))
        return 0 if phones else 1

    if not phones:
        print("Aucun téléphone détecté.")
        print("- Vérifie le câble (certains ne font que la charge).")
        print("- Déverrouille le téléphone ; sur Android, choisis le mode "
              "« Transfert de fichiers ».")
    else:
        print(f"{len(phones)} téléphone(s) détecté(s) :\n")
        for i, p in enumerate(phones, 1):
            title = " ".join(filter(None, (p.get("marque"), p.get("modele"))))
            print(f"[{i}] {title or p.get('nom') or 'Appareil inconnu'}")
            for key, label in (("nom", "Nom"), ("version", "Système"),
                               ("serie", "N° de série"), ("usb_id", "ID USB"),
                               ("etat", "État"), ("methode", "Détecté par"),
                               ("conseil", "Conseil")):
                if p.get(key):
                    print(f"    {label:12}: {p[key]}")
            print()

    if results["adb"] is None:
        print("Astuce : installe Android Platform Tools (adb) pour avoir le "
              "modèle exact d'un Android.")
    if results["ios"] is None:
        print("Astuce : installe libimobiledevice pour avoir le modèle exact "
              "d'un iPhone.")
    return 0 if phones else 1


if __name__ == "__main__":
    raise SystemExit(main())
