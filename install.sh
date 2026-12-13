#!/usr/bin/env bash
# Загрузчик для Linux и macOS: скачивает программу, ставит библиотеки и запускает.
# Использование:  bash <(curl -fsSL https://github.com/mihaildobr2011-a11y/bybit-options-terminal/releases/latest/download/install.sh)
set -euo pipefail
REPO="https://github.com/mihaildobr2011-a11y/bybit-options-terminal"
APP="${OPTIONS_TERMINAL_HOME:-$HOME/.bybit-options-terminal}"
mkdir -p "$APP"
cd "$APP"

PY=""
for v in python3.12 python3.11 python3.13 python3.10 python3; do
  if command -v "$v" >/dev/null && "$v" -c 'import sys; sys.exit(0 if (3,10)<=sys.version_info[:2]<=(3,13) else 1)'; then PY="$v"; break; fi
done
[ -n "$PY" ] || { echo "Нужен Python 3.10–3.13. Установите его (https://www.python.org/downloads/) и запустите снова."; exit 1; }

echo "[1/3] Скачиваю программу…"
curl -fsSL "$REPO/archive/refs/heads/main.tar.gz" -o src.tgz
rm -rf src && mkdir src && tar -xzf src.tgz -C src --strip-components=1 && rm src.tgz

echo "[2/3] Ставлю библиотеки (первый раз 2–5 минут)…"
[ -x venv/bin/python ] || "$PY" -m venv venv
venv/bin/python -m pip install -q --upgrade pip
venv/bin/python -m pip install -q -r src/requirements.txt

cat > run.sh <<EOF
#!/usr/bin/env bash
cd "$APP/src"
exec "$APP/venv/bin/python" -m streamlit run app/main.py --server.headless true --browser.gatherUsageStats false --server.port 8502
EOF
chmod +x run.sh
echo "[3/3] Запускаю: откройте http://localhost:8502 (в следующий раз: $APP/run.sh)"
exec ./run.sh
