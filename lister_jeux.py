"""Liste les jeux OpenSpiel disponibles, y compris celui de ce depot.

    python lister_jeux.py                 # tous les jeux, par famille
    python lister_jeux.py --simultanes    # seulement les jeux a coups simultanes
    python lister_jeux.py --cherche poker # filtre sur le nom
"""

import argparse

import pyspiel
import open_spiel.python.games  # noqa: F401  enregistre les jeux python_*
# enregistrent les jeux a champ moyen ecrits en Python
from open_spiel.python.mfg.games import (  # noqa: F401
    crowd_avoidance, crowd_modelling, dynamic_routing, linear_quadratic,
    normal_form_game, periodic_aversion, predator_prey)
import pursuit_game             # noqa: F401  enregistre python_pursuit_evasion

FAMILLES = [
    "Coups simultanes, plusieurs tours",
    "Coups simultanes, un seul tour (jeux matriciels...)",
    "Tour par tour, information parfaite",
    "Tour par tour, information imparfaite",
    "Un seul joueur",
    "Champ moyen (mean field)",
    "Transformations (demandent des parametres)",
]


def famille(jeu):
    if not jeu.default_loadable:
        return FAMILLES[6]
    if jeu.dynamics == pyspiel.GameType.Dynamics.MEAN_FIELD:
        return FAMILLES[5]
    if jeu.max_num_players == 1:
        return FAMILLES[4]
    if jeu.dynamics == pyspiel.GameType.Dynamics.SIMULTANEOUS:
        un_tour = jeu.information == pyspiel.GameType.Information.ONE_SHOT
        return FAMILLES[1] if un_tour else FAMILLES[0]
    parfaite = jeu.information == pyspiel.GameType.Information.PERFECT_INFORMATION
    return FAMILLES[2] if parfaite else FAMILLES[3]


def main():
    parser = argparse.ArgumentParser(description="Liste les jeux OpenSpiel.")
    parser.add_argument("--simultanes", action="store_true",
                        help="seulement les jeux a coups simultanes")
    parser.add_argument("--cherche", default="", help="texte a chercher dans le nom")
    args = parser.parse_args()

    groupes = {f: [] for f in FAMILLES}
    for jeu in pyspiel.registered_games():
        if args.simultanes and jeu.dynamics != pyspiel.GameType.Dynamics.SIMULTANEOUS:
            continue
        texte = f"{jeu.short_name} {jeu.long_name}".lower()
        if args.cherche.lower() in texte:
            groupes[famille(jeu)].append(jeu)

    for nom, jeux in groupes.items():
        if jeux:
            print(f"\n{nom} ({len(jeux)})")
            for jeu in sorted(jeux, key=lambda j: j.short_name):
                print(f"  {jeu.short_name:<36}{jeu.long_name}")
    print(f"\nTotal : {sum(map(len, groupes.values()))} jeux")


if __name__ == "__main__":
    main()
