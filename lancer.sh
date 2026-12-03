#!/usr/bin/env bash
# Lance PianoTuner. La première fois, installe ce qu'il faut (quelques minutes).
#   bash lancer.sh          -> avec le micro
#   bash lancer.sh --demo   -> avec le piano virtuel (sans micro)
set -e
cd "$(dirname "$0")"

if [ ! -x .venv/bin/pianotuner ]; then
    echo "== Première installation de PianoTuner =="
    if command -v apt-get >/dev/null 2>&1; then
        echo "Votre mot de passe peut être demandé (installation des bibliothèques audio/affichage)."
        sudo apt-get install -y python3-venv libportaudio2 libxcb-cursor0
    fi
    python3 -m venv .venv
    .venv/bin/pip install --upgrade pip
    .venv/bin/pip install -e .
    echo "== Installation terminée =="
fi

exec .venv/bin/pianotuner gui "$@"
