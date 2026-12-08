#!/data/data/com.termux/files/usr/bin/bash
# EXPERIMENTAL - runs Jarvis on the phone itself. Run inside the jarvis folder in Termux (from F-Droid).
set -e
pkg update -y && pkg upgrade -y
pkg install -y python clang make rust binutils libjpeg-turbo libpng freetype openssl libffi tur-repo
pkg install -y python-numpy python-pillow python-cryptography || true
pkg install -y python-pyarrow || echo "pyarrow package not found - pip will try to build it (slow)"
pip install --upgrade pip
pip install -r requirements.txt
termux-wake-lock || true
echo
echo "Start Jarvis:   streamlit run Jarvis.py"
echo "Then open http://localhost:8501 in Chrome and choose Add to Home screen."
