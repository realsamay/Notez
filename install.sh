#!/bin/bash
set -e

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DESKTOP_FILE="$HOME/.local/share/applications/notez.desktop"
ICON_PATH="$APP_DIR/assets/notez.png"

echo "Installing Notez desktop application..."

cd "$APP_DIR"

# Ensure venv exists and PyQt6 packages are installed
if [ ! -d ".venv" ]; then
    python3 -m venv .venv
    ./.venv/bin/pip install --upgrade pip
fi
./.venv/bin/python -c "import PyQt6.QtWebEngineWidgets" 2>/dev/null || ./.venv/bin/pip install -r requirements.txt

# Create desktop entry
mkdir -p "$HOME/.local/share/applications"

cat << EOF > "$DESKTOP_FILE"
[Desktop Entry]
Name=Notez
Comment=Simple and Secure Desktop Notes App
Exec=$APP_DIR/.venv/bin/python $APP_DIR/app.py
Icon=$ICON_PATH
Terminal=false
Type=Application
Categories=Office;Utility;
StartupNotify=true
StartupWMClass=Notez
EOF

chmod +x "$DESKTOP_FILE"
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true

echo "Notez installed successfully! You can now launch it from your application menu or run:"
echo "$APP_DIR/.venv/bin/python $APP_DIR/app.py"
