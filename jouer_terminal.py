"""Jouer dans le terminal, a l'attrapeur-attrape ou a un jeu OpenSpiel a 2 joueurs.

    python jouer_terminal.py                           # vous etes l'evade
    python jouer_terminal.py --joueur 0                # vous etes le poursuivant
    python jouer_terminal.py --jeu tic_tac_toe         # morpion contre MCTS
    python jouer_terminal.py --jeu connect_four --contre hasard

A chaque tour, tapez le numero d'un coup, ou q pour quitter.
"""

import argparse
import os
import pickle
import random

import numpy as np
import pyspiel
import open_spiel.python.games  # noqa: F401  enregistre les jeux python_*
from open_spiel.python.algorithms import mcts

import pursuit_game  # noqa: F401  enregistre python_pursuit_evasion

POURSUITE = "python_pursuit_evasion"
FICHIER_EQUILIBRE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                 "equilibrium.pkl")


# ------------------------------------------------------------- adversaires
def hasard(etat, joueur):
    return random.choice(etat.legal_actions(joueur))


def creer_equilibre():
    """Strategie optimale de l'attrapeur-attrape, calculee par solve_minimax.py."""
    with open(FICHIER_EQUILIBRE, "rb") as fh:
        solution = pickle.load(fh)
    politiques = [solution["policy0"], solution["policy1"]]

    def equilibre(etat, joueur):
        probas = np.clip(politiques[joueur][etat.state_key()], 0, None)
        return random.choices(range(len(probas)), probas)[0]
    return equilibre


def creer_mcts(jeu, simulations=500):
    bot = mcts.MCTSBot(jeu, uct_c=2, max_simulations=simulations,
                       evaluator=mcts.RandomRolloutEvaluator())
    return lambda etat, joueur: bot.step(etat)


def choisir_adversaire(jeu, nom="auto"):
    """'auto' prend le meilleur adversaire disponible pour ce jeu."""
    infos = jeu.get_type()
    mcts_possible = (
        infos.dynamics == pyspiel.GameType.Dynamics.SEQUENTIAL
        and infos.information == pyspiel.GameType.Information.PERFECT_INFORMATION)
    if nom == "auto":
        if infos.short_name == POURSUITE and os.path.exists(FICHIER_EQUILIBRE):
            nom = "equilibre"
        else:
            nom = "mcts" if mcts_possible else "hasard"
    if nom == "equilibre":
        if infos.short_name != POURSUITE:
            raise SystemExit("L'equilibre n'est calcule que pour l'attrapeur-attrape.")
        return nom, creer_equilibre()
    if nom == "mcts":
        if not mcts_possible:
            raise SystemExit("MCTS demande un jeu tour par tour ou tout est visible.")
        return nom, creer_mcts(jeu)
    return nom, hasard


# ------------------------------------------------------------------ partie
def resoudre_hasard(etat):
    """Tire au sort tant que c'est au hasard de jouer (des, glissade...)."""
    while etat.is_chance_node():
        issues, probas = zip(*etat.chance_outcomes())
        etat.apply_action(int(random.choices(issues, probas)[0]))


def afficher(etat, joueur):
    """Montre la position, sans reveler les informations cachees."""
    infos = etat.get_game().get_type()
    cachee = infos.information == pyspiel.GameType.Information.IMPERFECT_INFORMATION
    if cachee and infos.provides_observation_string:
        print(f"\nCe que vous voyez : {etat.observation_string(joueur)}")
    else:
        print(f"\n{etat}")


def demander(etat, joueur):
    coups = etat.legal_actions(joueur)
    print("  ".join(f"[{c}] {etat.action_to_string(joueur, c)}" for c in coups))
    while True:
        saisie = input("Votre coup : ").strip()
        if saisie.lower() == "q":
            raise SystemExit("Partie abandonnee.")
        if saisie.isdigit() and int(saisie) in coups:
            return int(saisie)
        print("Tapez un des numeros entre crochets, ou q pour quitter.")


def jouer(nom_jeu=POURSUITE, joueur=1, contre="auto", choisir=demander):
    """Joue une partie et renvoie votre gain.

    `choisir(etat, joueur)` donne votre coup : le clavier par defaut, mais on peut
    passer n'importe quelle fonction, par exemple `hasard`.
    """
    jeu = pyspiel.load_game(nom_jeu)
    if jeu.num_players() != 2:
        raise SystemExit("Ce script ne gere que les jeux a 2 joueurs.")
    nom, adversaire = choisir_adversaire(jeu, contre)
    print(f"{jeu.get_type().long_name}, contre : {nom}")

    etat = jeu.new_initial_state()
    while True:
        resoudre_hasard(etat)
        if etat.is_terminal():
            break
        if etat.is_simultaneous_node():
            afficher(etat, joueur)
            coups = [0, 0]
            coups[joueur] = choisir(etat, joueur)
            coups[1 - joueur] = adversaire(etat, 1 - joueur)
            print("Coups joues :", " / ".join(
                etat.action_to_string(j, coups[j]) for j in (0, 1)))
            etat.apply_actions(coups)
        elif etat.current_player() == joueur:
            afficher(etat, joueur)
            etat.apply_action(choisir(etat, joueur))
        else:
            coup = adversaire(etat, 1 - joueur)
            print("Adversaire :", etat.action_to_string(1 - joueur, coup))
            etat.apply_action(coup)

    gain = etat.returns()[joueur]
    resultat = "gagne" if gain > 0 else "perdu" if gain < 0 else "fait match nul"
    print(f"\n{etat}\nVous avez {resultat} (gain {gain:+.2f}).")
    return gain


def main():
    parser = argparse.ArgumentParser(description="Jouer dans le terminal.")
    parser.add_argument("--jeu", default=POURSUITE, help="nom OpenSpiel du jeu")
    parser.add_argument("--joueur", type=int, choices=(0, 1), default=None,
                        help="0 ou 1 (poursuite : 0 = poursuivant, 1 = evade)")
    parser.add_argument("--contre", default="auto",
                        choices=("auto", "equilibre", "mcts", "hasard"))
    args = parser.parse_args()
    joueur = args.joueur
    if joueur is None:
        joueur = 1 if args.jeu == POURSUITE else 0
    try:
        jouer(args.jeu, joueur, args.contre)
    except (EOFError, KeyboardInterrupt):
        print("\nPartie abandonnee.")


if __name__ == "__main__":
    main()
