"""Combats Pokemon animes dans le navigateur, avec le raisonnement du bot.

    .venv/bin/python combat_web.py      puis http://127.0.0.1:8200

Deux modes : regarder deux IA s'affronter, ou jouer soi-meme contre une IA.
Les animations viennent du site de Pokemon Showdown : il faut Internet.
"""

import argparse
import asyncio
import json
import logging
import threading
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from poke_env.concurrency import POKE_LOOP
from poke_env.player import Player

from bot import (
    DOSSIER, SIMULATEUR, decrire_position, forme_actuelle, nom_attaque, nom_pokemon)
from joueurs import BOTS, creer, lancer_serveur


class Humain(Player):
    """Attend que la personne clique sur un coup dans la page."""

    demande = 0
    options = None
    choix = None
    fiches = None

    async def choose_move(self, combat):
        ordres, options = [], []
        try:   # talents, objets, stats, description des attaques
            position, _, _ = decrire_position(combat)
            self.fiches = await SIMULATEUR.demander(position | {"fiches": True})
            actives = (combat.last_request.get("active") or [{}])[0].get("moves", [])
            self.fiches["pp"] = {a["id"]: [a["pp"], a["maxpp"]] for a in actives if "pp" in a}
        except Exception:
            self.logger.exception("Fiches indisponibles")   # on peut jouer sans
            self.fiches = None

        def ajouter(ordre, **details):
            ordres.append(ordre)
            options.append(details)

        for a in combat.available_moves:
            infos = {"nom": nom_attaque(a), "id": a.id, "type": a.type.name.lower(),
                     "puissance": a.base_power}
            ajouter(self.create_order(a), genre="attaque", **infos)
            if combat.can_mega_evolve:
                ajouter(self.create_order(a, mega=True), genre="mega", **infos)
        for m in combat.available_switches:
            ajouter(self.create_order(m), genre="changement", nom=nom_pokemon(m),
                    espece=forme_actuelle(m),
                    pv=round(100 * m.current_hp_fraction),
                    types=[t.name.lower() for t in m.types if t])
        if not ordres:
            return self.choose_random_move(combat)
        self.choix, self.options = None, options
        self.demande += 1
        while self.choix is None:
            await asyncio.sleep(0.05)
        self.options = None
        return ordres[self.choix]


def filmer(joueur, journal):
    """Copie dans `journal` tout ce que ce joueur voit du combat."""
    original = joueur._handle_battle_message

    async def avec_copie(messages):
        journal.extend("|".join(m) for m in messages[1:]
                       if len(m) > 1 and m[1] not in ("request", "error"))
        await original(messages)
    joueur._handle_battle_message = avec_copie
    joueur.ps_client._on_battle_message = avec_copie


class Combat:
    numero = 0

    def __init__(self, mode, bot, adversaire):
        Combat.numero += 1
        self.id, self.mode, self.journal, self.erreur = Combat.numero, mode, [], None
        nom_bot, classe_bot = BOTS[bot]
        if mode == "regarder" and bot == adversaire:
            nom_bot += " 1"
        self.bot = creer(classe_bot, nom_bot)
        if mode == "jouer":
            self.autre = creer(Humain, "Vous")
            self.camera = self.autre
        else:
            nom, classe = BOTS[adversaire]
            self.autre = creer(classe, nom + (" 2" if bot == adversaire else ""))
            self.camera = self.bot
        filmer(self.camera, self.journal)
        self.tache = asyncio.run_coroutine_threadsafe(self._jouer(), POKE_LOOP)

    async def _jouer(self):
        try:
            await self.camera.battle_against(
                self.autre if self.camera is self.bot else self.bot, n_battles=1)
        except Exception as exc:
            self.erreur = f"{type(exc).__name__} : {exc}"
        finally:
            for j in (self.bot, self.autre):
                await j.ps_client.stop_listening()

    def abandonner(self):
        self.tache.cancel()

    def choisir(self, demande, i):
        h = self.autre
        if self.mode != "jouer" or h.options is None or demande != h.demande:
            raise ValueError("ce n'est pas le moment de jouer")
        if h.choix is not None or not 0 <= i < len(h.options):
            raise ValueError("coup impossible")
        h.choix = i

    def en_json(self, depuis):
        partie = next(iter(self.camera.battles.values()), None)
        fini = bool(partie and partie.finished)
        # En mode "jouer", on ne montre une reflexion qu'une fois le tour passe :
        # sinon la page revelerait le coup du bot avant le votre.
        def visibles(joueur):
            if not hasattr(joueur, "reflexions"):
                return None   # ce joueur ne remplit pas de tableau
            return [asdict(r) for l in list(joueur.reflexions.values()) for r in list(l)
                    if self.mode == "regarder" or fini or (partie and r.tour < partie.turn)]
        h = self.autre if self.mode == "jouer" else None
        attente = bool(h and h.options is not None and h.choix is None and not fini)
        return {
            "id": self.id, "mode": self.mode, "journal": self.journal[depuis:],
            "total": len(self.journal), "fini": fini, "erreur": self.erreur,
            "role": partie.player_role if partie else None,
            "bot": self.bot.username.rsplit(" ", 1)[0],
            "adversaire": self.autre.username.rsplit(" ", 1)[0],
            "gagne": partie.won if fini else None, "reflexions": [visibles(self.bot), visibles(self.autre)],
            "demande": h.demande if attente else None,
            "options": h.options if attente else None,
            "fiches": h.fiches if attente else None,
        }


def creer_serveur(port):
    actuel, verrou = {"combat": None}, threading.Lock()

    class Requete(BaseHTTPRequestHandler):
        def _repondre(self, code, corps, genre="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", f"{genre}; charset=utf-8")
            self.send_header("Content-Length", str(len(corps)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(corps)

        def _json(self, code, objet):
            self._repondre(code, json.dumps(objet).encode())

        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/":
                self._repondre(200, (DOSSIER / "combat_web.html").read_bytes(), "text/html")
            elif url.path == "/etat":
                try:
                    depuis = max(0, int(parse_qs(url.query).get("depuis", ["0"])[0]))
                except ValueError:
                    return self._json(400, {"erreur": "parametre invalide"})
                with verrou:
                    c = actuel["combat"]
                    self._json(200, c.en_json(depuis) if c else {"id": None})
            else:
                self._json(404, {"erreur": "page inconnue"})

        def do_POST(self):
            try:
                taille = min(int(self.headers.get("Content-Length", 0)), 1000)
                d = json.loads(self.rfile.read(taille) or b"{}")
                with verrou:
                    if self.path == "/nouveau":
                        if (d["mode"] not in ("regarder", "jouer")
                                or d["bot"] not in BOTS or d["adversaire"] not in BOTS):
                            raise ValueError("choix inconnu")
                        if actuel["combat"]:
                            actuel["combat"].abandonner()
                        actuel["combat"] = Combat(d["mode"], d["bot"], d["adversaire"])
                    elif self.path == "/choisir":
                        if not actuel["combat"]:
                            raise ValueError("aucun combat en cours")
                        actuel["combat"].choisir(int(d["demande"]), int(d["i"]))
                    else:
                        raise ValueError("demande inconnue")
                    self._json(200, {"id": actuel["combat"].id})
            except (ValueError, KeyError, TypeError) as exc:
                self._json(400, {"erreur": str(exc)})

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Requete)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Combats Pokemon dans le navigateur.")
    parser.add_argument("--port", type=int, default=8200)
    port = parser.parse_args().port
    try:
        serveur = creer_serveur(port)
    except OSError as exc:
        raise SystemExit(f"Port {port} indisponible ({exc.strerror}). Essayez --port 8201.")
    showdown = lancer_serveur()
    print(f"Ouvrez http://127.0.0.1:{port} (Ctrl+C pour arreter)")
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        print("\nArret.")
        logging.disable()   # le combat coupe en plein tour n'est pas une erreur
    finally:
        if showdown:
            showdown.terminate()
