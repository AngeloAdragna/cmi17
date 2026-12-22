#!/bin/sh
# Installe tout ce qu'il faut dans ce dossier, sans rien changer ailleurs.
# A relancer sans risque : les etapes deja faites sont ignorees.
set -e
cd "$(dirname "$0")"
VERSION=8d01c971dc3896917e331e34fa43fe266fc71f93   # version de Showdown testee

echo "1/3 Bibliotheques Python"
[ -d .venv ] || python3.12 -m venv .venv
.venv/bin/python -m pip install -q -r requirements.txt

echo "2/3 Node.js 24"
[ -x outils/node_modules/.bin/node ] || npm install --prefix outils --no-audit --no-fund --silent node@24
PATH="$PWD/outils/node_modules/.bin:$PATH"

echo "3/3 Serveur Pokemon Showdown"
if [ ! -d serveur/.git ]; then
  git init -q serveur
  git -C serveur fetch -q --depth 1 https://github.com/smogon/pokemon-showdown.git $VERSION
  git -C serveur checkout -q FETCH_HEAD
fi
cd serveur
[ -d node_modules ] || npm install --no-audit --no-fund --silent
[ -f config/config.js ] || cp config/config-example.js config/config.js
# le serveur n'ecoute que sur cette machine
grep -q "cmi17" config/config.js || printf "\n// cmi17\nexports.bindaddress = '127.0.0.1';\nexports.repl = false;\n" >> config/config.js
node build
echo "Installation terminee. Lancez : ./serveur.sh"
