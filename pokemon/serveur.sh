#!/bin/sh
# Lance le serveur Showdown local sur le port 8100. Ctrl+C pour arreter.
# --no-security : pas de mot de passe. Sans danger ici, il n'ecoute que sur cette machine.
cd "$(dirname "$0")/serveur" || exit 1
PATH="$PWD/../outils/node_modules/.bin:$PATH" exec node pokemon-showdown start --no-security 8100
