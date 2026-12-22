"""Les joueurs disponibles, et le serveur Showdown local."""

import socket
import subprocess
import time
import uuid

from poke_env import AccountConfiguration, ServerConfiguration
from poke_env.battle import Move
from poke_env.player import MaxBasePowerPlayer, RandomPlayer, SimpleHeuristicsPlayer

from bot import DOSSIER, BotOpenSpiel, BotPrudent

PORT = 8100
# Pokemon Champions : Mega-Evolution, pas de Teracristal. Tout le monde au niveau 50.
FORMAT = "gen9championsrandombattle@@@Adjust Level = 50"
# Uniquement le serveur local : jamais le site public.
SERVEUR = ServerConfiguration(f"ws://127.0.0.1:{PORT}/showdown/websocket", "")


class AvecMega:
    """Les bots de poke-env oublient la Mega-Evolution : ici, ils la font des que possible."""

    def choose_move(self, combat):
        ordre = super().choose_move(combat)
        if combat.can_mega_evolve and isinstance(getattr(ordre, "order", None), Move):
            ordre.mega = True
        return ordre


class Heuristique(AvecMega, SimpleHeuristicsPlayer):
    pass


class Puissance(AvecMega, MaxBasePowerPlayer):
    pass


BOTS = {
    "openspiel": ("OpenSpiel", BotOpenSpiel),      # equilibre du tableau
    "prudent": ("Prudent", BotPrudent),            # meme tableau, sans hasard
    "heuristique": ("Heuristique", Heuristique),  # regles de poke-env
    "puissance": ("Puissance", Puissance),  # attaque la plus puissante
    "hasard": ("Hasard", RandomPlayer),
}


def creer(classe, nom, **options):
    """Cree un joueur connecte au serveur local. Pseudo unique, 18 caracteres au plus."""
    pseudo = f"{nom} {uuid.uuid4().hex[:4]}"
    # Showdown annonce le combat sans la regle ajoutee ("@@@...") : poke-env doit
    # comparer avec ce nom court.
    adaptee = type(classe.__name__, (classe,), {
        "format": property(lambda self: self._format.split("@@@")[0])})
    return adaptee(AccountConfiguration(pseudo, None), battle_format=FORMAT,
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
