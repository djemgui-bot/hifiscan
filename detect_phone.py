#!/usr/bin/env python3
"""Détecte les téléphones (Android / iPhone) branchés à l'ordinateur.

Fonctionne sous Linux, macOS et Windows, sans dépendance Python externe.

Méthodes utilisées (chacune est ignorée si l'outil n'est pas installé) :
  1. adb           - Android avec le débogage USB activé (modèle, version...)
  2. fastboot      - Android en mode bootloader
  3. libimobiledevice (idevice_id / ideviceinfo) - iPhone / iPad
  4. Énumération USB du système - tout téléphone branché, même sans pilote
     (identifié par l'identifiant fabricant USB)

Usage :
  python3 detect_phone.py          # affichage lisible
  python3 detect_phone.py --json   # sortie JSON
Code de sortie : 0 si au moins un téléphone est trouvé, 1 sinon.
"""

from __future__ import annotations

import argparse
import json
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

# Identifiants fabricants USB (VID) de marques de téléphones.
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
    "2e04": "Nokia (HMD)",
    "19d2": "ZTE",
    "0b05": "Asus",
    "17ef": "Lenovo",
    "2ae5": "Fairphone",
    "0e8d": "MediaTek (appareil Android)",
    "05c6": "Qualcomm (appareil Android)",
    "1bbb": "Alcatel (TCL)",
}

# Ces fabricants produisent aussi claviers, souris, hubs... : on n'accepte
# leurs périphériques que si le nom ressemble à un téléphone/tablette.
AMBIGUOUS_VENDORS = {"05ac", "04e8", "0b05", "17ef", "1004", "0fce", "05c6", "12d1", "19d2"}

PHONE_KEYWORDS = re.compile(
    r"iphone|ipad|ipod|android|galaxy|pixel|phone|mobile|mtp|adb|"
    r"redmi|xiaomi|oneplus|moto|xperia|nexus|smartphone|handset",
    re.IGNORECASE,
)

# Plage de product ID USB utilisée par Apple pour iPhone/iPad/iPod.
APPLE_IOS_PIDS = range(0x1290, 0x12B0)


def run(cmd: list[str], timeout: float = 10) -> str | None:
    """Exécute une commande et renvoie sa sortie, ou None si impossible."""
    if not shutil.which(cmd[0]):
        return None
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return res.stdout


# --------------------------------------------------------------------------
# 1. adb
# --------------------------------------------------------------------------
def detect_adb() -> list[dict]:
    out = run(["adb", "devices", "-l"])
    if out is None:
        return []
    phones = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 2 or line.startswith("*"):
            continue
        serial, state = parts[0], parts[1]
        info = dict(p.split(":", 1) for p in parts[2:] if ":" in p)
        phone = {
            "source": "adb",
            "os": "Android",
            "serial": serial,
            "state": state,
            "model": info.get("model", "").replace("_", " ") or None,
        }
        if state == "device":
            props = {
                "brand": "ro.product.brand",
                "manufacturer": "ro.product.manufacturer",
                "model": "ro.product.model",
                "android_version": "ro.build.version.release",
                "sdk": "ro.build.version.sdk",
            }
            for key, prop in props.items():
                val = run(["adb", "-s", serial, "shell", "getprop", prop])
                if val and val.strip():
                    phone[key] = val.strip()
        elif state == "unauthorized":
            phone["hint"] = "Accepte l'autorisation de débogage USB sur l'écran du téléphone."
        phones.append(phone)
    return phones


# --------------------------------------------------------------------------
# 2. fastboot
# --------------------------------------------------------------------------
def detect_fastboot() -> list[dict]:
    out = run(["fastboot", "devices"])
    if not out:
        return []
    return [
        {"source": "fastboot", "os": "Android (bootloader)", "serial": line.split()[0]}
        for line in out.splitlines()
        if line.strip()
    ]


# --------------------------------------------------------------------------
# 3. libimobiledevice (iPhone)
# --------------------------------------------------------------------------
def detect_ios() -> list[dict]:
    out = run(["idevice_id", "-l"])
    if not out:
        return []
    phones = []
    for udid in out.split():
        phone = {"source": "libimobiledevice", "os": "iOS", "serial": udid}
        keys = {
            "name": "DeviceName",
            "model": "ProductType",
            "ios_version": "ProductVersion",
        }
        for key, k in keys.items():
            val = run(["ideviceinfo", "-u", udid, "-k", k])
            if val and val.strip():
                phone[key] = val.strip()
        if len(phone) == 3:
            phone["hint"] = "Déverrouille l'iPhone et touche « Se fier à cet ordinateur »."
        phones.append(phone)
    return phones


# --------------------------------------------------------------------------
# 4. Énumération USB
# --------------------------------------------------------------------------
def usb_linux() -> list[dict]:
    devices = []
    for dev in Path("/sys/bus/usb/devices").glob("*"):
        vid_file = dev / "idVendor"
        if not vid_file.exists():
            continue

        def read(name: str) -> str | None:
            try:
                return (dev / name).read_text().strip()
            except OSError:
                return None

        devices.append({
            "vid": read("idVendor"),
            "pid": read("idProduct"),
            "manufacturer": read("manufacturer"),
            "product": read("product"),
            "serial": read("serial"),
        })
    return devices


def usb_macos() -> list[dict]:
    devices = []
    for datatype in ("SPUSBDataType", "SPUSBHostDataType"):
        out = run(["system_profiler", datatype, "-json"], timeout=30)
        if not out:
            continue
        try:
            data = json.loads(out)
        except json.JSONDecodeError:
            continue

        def walk(node):
            if isinstance(node, dict):
                vid = node.get("vendor_id") or node.get("USBDeviceKeyVendorID")
                pid = node.get("product_id") or node.get("USBDeviceKeyProductID")
                if vid:
                    m_vid = re.search(r"0x([0-9a-fA-F]{1,4})", str(vid))
                    m_pid = re.search(r"0x([0-9a-fA-F]{1,4})", str(pid or ""))
                    devices.append({
                        "vid": m_vid.group(1).zfill(4).lower() if m_vid else None,
                        "pid": m_pid.group(1).zfill(4).lower() if m_pid else None,
                        "manufacturer": node.get("manufacturer")
                        or node.get("USBDeviceKeyVendorName"),
                        "product": node.get("_name"),
                        "serial": node.get("serial_num")
                        or node.get("USBDeviceKeySerialNumber"),
                    })
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)

        walk(data)
        if devices:
            break
    return devices


def usb_windows() -> list[dict]:
    ps = (
        "Get-CimInstance Win32_PnPEntity | "
        "Where-Object { $_.PNPDeviceID -like 'USB\\VID_*' -or $_.PNPClass -eq 'WPD' } | "
        "Select-Object Name, Manufacturer, PNPDeviceID, PNPClass | ConvertTo-Json"
    )
    out = run(["powershell", "-NoProfile", "-Command", ps], timeout=30)
    if not out or not out.strip():
        return []
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        return []
    if isinstance(data, dict):
        data = [data]
    devices = []
    for d in data:
        pnp = d.get("PNPDeviceID") or ""
        m = re.search(r"VID_([0-9A-F]{4})&PID_([0-9A-F]{4})", pnp, re.IGNORECASE)
        devices.append({
            "vid": m.group(1).lower() if m else None,
            "pid": m.group(2).lower() if m else None,
            "manufacturer": d.get("Manufacturer"),
            "product": d.get("Name"),
            "serial": pnp.rsplit("\\", 1)[-1] if "\\" in pnp else None,
            "wpd": d.get("PNPClass") == "WPD",
        })
    return devices


def looks_like_phone(dev: dict) -> bool:
    vid = (dev.get("vid") or "").lower()
    text = " ".join(str(dev.get(k) or "") for k in ("manufacturer", "product"))
    if dev.get("wpd"):  # Windows Portable Device = téléphone/lecteur en MTP
        return True
    if vid not in PHONE_VENDORS:
        return bool(PHONE_KEYWORDS.search(text)) and "hub" not in text.lower()
    if vid == "05ac":
        try:
            if int(dev.get("pid") or "0", 16) in APPLE_IOS_PIDS:
                return True
        except ValueError:
            pass
        return bool(re.search(r"iphone|ipad|ipod", text, re.IGNORECASE))
    if vid in AMBIGUOUS_VENDORS:
        return bool(PHONE_KEYWORDS.search(text))
    return True


def detect_usb() -> list[dict]:
    system = platform.system()
    if system == "Linux":
        devices = usb_linux()
    elif system == "Darwin":
        devices = usb_macos()
    elif system == "Windows":
        devices = usb_windows()
    else:
        devices = []

    phones, seen = [], set()
    for dev in devices:
        if not looks_like_phone(dev):
            continue
        key = (dev.get("vid"), dev.get("pid"), dev.get("serial"))
        if key in seen:
            continue
        seen.add(key)
        vid = (dev.get("vid") or "").lower()
        phones.append({
            "source": "usb",
            "brand": PHONE_VENDORS.get(vid) or dev.get("manufacturer"),
            "manufacturer": dev.get("manufacturer"),
            "product": dev.get("product"),
            "usb_id": f"{dev.get('vid')}:{dev.get('pid')}",
            "serial": dev.get("serial"),
        })
    return phones


# --------------------------------------------------------------------------
# Affichage
# --------------------------------------------------------------------------
LABELS = {
    "source": "Détecté via",
    "os": "Système",
    "brand": "Marque",
    "manufacturer": "Fabricant",
    "name": "Nom",
    "model": "Modèle",
    "product": "Produit",
    "android_version": "Version Android",
    "sdk": "SDK",
    "ios_version": "Version iOS",
    "state": "État",
    "usb_id": "ID USB",
    "serial": "N° de série",
    "hint": "Conseil",
}


def print_report(phones: list[dict], tools: dict[str, bool]) -> None:
    print(f"Système hôte : {platform.system()} {platform.release()}")
    print("Outils : " + ", ".join(f"{t} {'✓' if ok else '✗'}" for t, ok in tools.items()))
    print()
    if not phones:
        print("Aucun téléphone détecté.\n")
        print("Vérifie que :")
        print("  • le câble transfère des données (pas seulement la charge) ;")
        print("  • le téléphone est déverrouillé ;")
        print("  • Android : mode USB « Transfert de fichiers » et, pour plus de détails,")
        print("    « Débogage USB » activé (Options pour les développeurs) + adb installé ;")
        print("  • iPhone : « Se fier à cet ordinateur » accepté + libimobiledevice installé.")
        return
    print(f"{len(phones)} téléphone(s) détecté(s) :\n")
    for i, phone in enumerate(phones, 1):
        print(f"[{i}]")
        for key, label in LABELS.items():
            if phone.get(key):
                print(f"    {label:<16}: {phone[key]}")
        print()


def main() -> int:
    parser = argparse.ArgumentParser(description="Détecte les téléphones branchés.")
    parser.add_argument("--json", action="store_true", help="sortie au format JSON")
    args = parser.parse_args()

    tools = {t: shutil.which(t) is not None for t in ("adb", "fastboot", "idevice_id")}

    detailed = detect_adb() + detect_fastboot() + detect_ios()
    usb = detect_usb()

    # Évite les doublons : un appareil déjà vu par adb/iOS n'est pas répété en USB.
    known_serials = {p.get("serial") for p in detailed if p.get("serial")}
    phones = detailed + [p for p in usb if p.get("serial") not in known_serials]

    if args.json:
        print(json.dumps({"host": platform.system(), "tools": tools, "phones": phones},
                         indent=2, ensure_ascii=False))
    else:
        print_report(phones, tools)
    return 0 if phones else 1


if __name__ == "__main__":
    sys.exit(main())
