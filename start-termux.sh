#!/data/data/com.termux/files/usr/bin/bash
set -e
cd "$(dirname "$0")"
command -v python >/dev/null 2>&1 || { echo 'Python is missing. Run: pkg install python'; exit 1; }
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if [ ! -f .env ]; then
  cp .env.example .env
  echo
  echo 'Created .env. Edit it and set ADMIN_PASSWORD and SESSION_SECRET, then run this script again.'
  exit 0
fi
set -a
. ./.env
set +a
IP=$(ip route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src"){print $(i+1); exit}}')
[ -n "$IP" ] || IP="127.0.0.1"
URL="http://${IP}:${PORT:-5004}/"
echo
printf 'SAMIR LIKE BOT URL: %s\n' "$URL"
if command -v termux-clipboard-set >/dev/null 2>&1; then printf '%s' "$URL" | termux-clipboard-set && echo 'URL copied to clipboard.'; fi
echo 'Keep Termux open while the server is running. Press CTRL+C to stop.'
exec python app.py
