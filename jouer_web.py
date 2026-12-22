"""Jouer a l'attrapeur-attrape dans le navigateur.

    python jouer_web.py              # puis ouvrir http://127.0.0.1:8000
    python jouer_web.py --port 8080

Le serveur n'ecoute que sur cette machine. Les regles restent dans OpenSpiel :
la page envoie un coup et affiche l'etat renvoye.
"""

import argparse
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pyspiel

import jouer_terminal as jt
import pursuit_game as pg

PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "jouer_web.html")


class Partie:
    def __init__(self, joueur=1):
        self.jeu = pyspiel.load_game(jt.POURSUITE)
        self.nom_adversaire, self.adversaire = jt.choisir_adversaire(self.jeu)
        self.nouvelle(joueur)

    def nouvelle(self, joueur):
        self.joueur = joueur
        self.etat = self.jeu.new_initial_state()
        self.dernier = None
        self.immobile = [False, False]

    def coup(self, action):
        if self.etat.is_terminal():
            return
        if action not in self.etat.legal_actions(self.joueur):
            raise ValueError("coup interdit")
        coups = [0, 0]
        coups[self.joueur] = action
        coups[1 - self.joueur] = self.adversaire(self.etat, 1 - self.joueur)
        avant = (self.etat._pursuer, self.etat._evader)
        self.etat.apply_actions(coups)
        jt.resoudre_hasard(self.etat)
        apres = (self.etat._pursuer, self.etat._evader)
        self.dernier = coups
        # a voulu bouger mais a glisse, ou s'est heurte au bord
        self.immobile = [coups[j] != 0 and avant[j] == apres[j] for j in (0, 1)]

    def en_json(self):
        e = self.etat
        return {"lignes": pg.NUM_ROWS, "colonnes": pg.NUM_COLS,
                "poursuivant": e._pursuer, "evade": e._evader,
                "tour": e._turn, "tours_max": pg.MAX_TURNS,
                "joueur": self.joueur, "adversaire": self.nom_adversaire,
                "fini": e.is_terminal(), "attrape": e.captured(),
                "dernier": self.dernier, "immobile": self.immobile}


def creer_serveur(port=8000):
    partie, verrou = Partie(), threading.Lock()

    class Requete(BaseHTTPRequestHandler):
        def _repondre(self, code, corps, genre):
            self.send_response(code)
            self.send_header("Content-Type", f"{genre}; charset=utf-8")
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

        def _json(self, code, objet):
            self._repondre(code, json.dumps(objet).encode(), "application/json")

        def do_GET(self):
            if self.path == "/":
                with open(PAGE, "rb") as fh:
                    self._repondre(200, fh.read(), "text/html")
            elif self.path == "/etat":
                with verrou:
                    self._json(200, partie.en_json())
            else:
                self._json(404, {"erreur": "page inconnue"})

        def do_POST(self):
            try:
                taille = min(int(self.headers.get("Content-Length", 0)), 1000)
                donnees = json.loads(self.rfile.read(taille) or b"{}")
                with verrou:
                    if self.path == "/coup":
                        partie.coup(donnees["action"])
                    elif self.path == "/nouvelle" and donnees["joueur"] in (0, 1):
                        partie.nouvelle(donnees["joueur"])
                    else:
                        raise ValueError("demande inconnue")
                    self._json(200, partie.en_json())
            except (ValueError, KeyError, TypeError) as exc:
                self._json(400, {"erreur": str(exc)})

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Requete)


def demarrer(port=8000):
    """Lance le serveur en arriere-plan (pour le notebook). Arret : .shutdown()."""
    serveur = creer_serveur(port)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    return serveur


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Jouer dans le navigateur.")
    parser.add_argument("--port", type=int, default=8000)
    port = parser.parse_args().port
    try:
        serveur = creer_serveur(port)
    except OSError as exc:
        raise SystemExit(f"Port {port} indisponible ({exc.strerror}). Essayez --port 8080.")
    print(f"Ouvrez http://127.0.0.1:{port} (Ctrl+C pour arreter)")
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        print("\nServeur arrete.")
