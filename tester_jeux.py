"""Verifie quels jeux OpenSpiel tournent vraiment, sans aucun reglage.

Chaque jeu est charge par son nom, puis 3 parties sont jouees jusqu'au bout avec
des coups au hasard. Cela prouve que le jeu tourne, pas que ses regles sont justes.

    python tester_jeux.py         # tous les jeux (environ une minute)
    python tester_jeux.py chess   # un seul jeu
"""

import random
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pyspiel

import lister_jeux  # enregistre tous les jeux

PARTIES = 3
DELAI = 30      # secondes par jeu
EN_PARALLELE = 4


def jouer(nom):
    jeu = pyspiel.load_game(nom)
    for graine in range(PARTIES):
        random.seed(graine)
        etat = jeu.new_initial_state()
        while not etat.is_terminal():
            if etat.is_chance_node():
                issues, probas = zip(*etat.chance_outcomes())
                etat.apply_action(int(random.choices(issues, probas)[0]))
            elif etat.current_player() == pyspiel.PlayerId.MEAN_FIELD:
                support = etat.distribution_support()
                etat.update_distribution([1 / len(support)] * len(support)
                                         if support else [])
            elif etat.is_simultaneous_node():
                etat.apply_actions([random.choice(etat.legal_actions(j) or [0])
                                    for j in range(jeu.num_players())])
            else:
                etat.apply_action(random.choice(etat.legal_actions()))
        assert len(etat.returns()) == jeu.num_players()


def tester(jeu):
    """Un processus par jeu : un plantage n'arrete pas les autres."""
    try:
        res = subprocess.run([sys.executable, __file__, jeu.short_name],
                             capture_output=True, text=True, timeout=DELAI)
    except subprocess.TimeoutExpired:
        return jeu, f"plus de {DELAI} s"
    if res.returncode == 0:
        return jeu, None
    return jeu, (res.stderr.strip().splitlines() or ["erreur inconnue"])[-1]


def main():
    jeux = sorted(pyspiel.registered_games(), key=lambda j: j.short_name)
    with ThreadPoolExecutor(EN_PARALLELE) as pool:
        resultats = list(pool.map(tester, jeux))

    for famille in lister_jeux.FAMILLES:
        noms = [j.short_name for j, erreur in resultats
                if erreur is None and lister_jeux.famille(j) == famille]
        print(f"\n{famille} ({len(noms)})\n  {', '.join(noms)}")

    echecs = [(j, e) for j, e in resultats if e is not None]
    print(f"\nNe tournent pas sans reglage ({len(echecs)})")
    for jeu, erreur in echecs:
        print(f"  {jeu.short_name:<30}{erreur[:90]}")
    print(f"\n{len(jeux)} jeux enregistres, {len(jeux) - len(echecs)} tournent sans reglage")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        jouer(sys.argv[1])
        print(f"{sys.argv[1]} : OK")
    else:
        main()
