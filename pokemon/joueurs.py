"""Les joueurs disponibles, et le serveur Showdown local."""

import socket
import subprocess
import time
import uuid

from poke_env import AccountConfiguration, ServerConfiguration
from poke_env.player import MaxBasePowerPlayer, RandomPlayer, SimpleHeuristicsPlayer

from bot import DOSSIER, BotOpenSpiel, BotPrudent

PORT = 8100
FORMAT = "gen9randombattle"
# Uniquement le serveur local : jamais le site public.
SERVEUR = ServerConfiguration(f"ws://127.0.0.1:{PORT}/showdown/websocket", "")

BOTS = {
    "openspiel": ("OpenSpiel", BotOpenSpiel),      # equilibre du tableau
    "prudent": ("Prudent", BotPrudent),            # meme tableau, sans hasard
    "heuristique": ("Heuristique", SimpleHeuristicsPlayer),  # regles de poke-env
    "puissance": ("Puissance", MaxBasePowerPlayer),  # attaque la plus puissante
    "hasard": ("Hasard", RandomPlayer),
}


def creer(classe, nom, **options):
    """Cree un joueur connecte au serveur local, avec un pseudo unique."""
    pseudo = f"{nom} {uuid.uuid4().hex[:5]}"
    return classe(AccountConfiguration(pseudo, None), battle_format=FORMAT,
                  server_configuration=SERVEUR, **options)


def serveur_actif():
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def lancer_serveur():
    """Demarre Showdown s'il ne tourne pas. Renvoie le processus, ou None."""
    if serveur_actif():
        return None
    if not (DOSSIER / "serveur/dist").exists():
        raise SystemExit("Showdown n'est pas installe. Lancez d'abord : ./installer.sh")
    print("Demarrage du serveur Showdown local...")
    processus = subprocess.Popen([str(DOSSIER / "serveur.sh")],
                                 stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(120):
        if serveur_actif():
            return processus
        if processus.poll() is not None:
            break
        time.sleep(0.5)
    processus.terminate()
    raise SystemExit("Le serveur n'a pas demarre. Lancez ./serveur.sh pour voir l'erreur.")
