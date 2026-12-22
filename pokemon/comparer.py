"""Fait jouer le bot OpenSpiel contre les autres et mesure ses victoires.

    .venv/bin/python comparer.py                 # 100 combats par adversaire
    .venv/bin/python comparer.py --combats 20    # plus rapide, moins precis
"""

import argparse
import asyncio
import math
from concurrent.futures import ProcessPoolExecutor

from joueurs import BOTS, creer, lancer_serveur


def intervalle(gagnes, total):
    """Intervalle de confiance a 95 % (Wilson)."""
    p, z = gagnes / total, 1.96
    centre = p + z * z / (2 * total)
    ecart = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    return [(centre + s * ecart) / (1 + z * z / total) for s in (-1, 1)]


async def _duel(a, b, combats):
    joueurs = [creer(BOTS[x][1], BOTS[x][0], max_concurrent_battles=4) for x in (a, b)]
    await joueurs[0].battle_against(joueurs[1], n_battles=combats)
    return (joueurs[0].n_won_battles, joueurs[0].n_finished_battles,
            sum(getattr(j, "erreurs", 0) for j in joueurs))


def duel(a, b, combats):
    return asyncio.run(_duel(a, b, combats))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--combats", type=int, default=100)
    parser.add_argument("--bot", choices=BOTS, default="openspiel")
    args = parser.parse_args()
    if args.combats < 1:
        parser.error("--combats doit valoir au moins 1")

    showdown = lancer_serveur()
    try:
        adversaires = [b for b in BOTS if b != args.bot]
        print(f"{args.combats} combats Champions Random Battle contre chaque adversaire...\n")
        print(f"{BOTS[args.bot][0]} contre   victoires   intervalle a 95 %")
        with ProcessPoolExecutor(4) as pool:
            taches = {b: pool.submit(duel, args.bot, b, args.combats) for b in adversaires}
            for b, tache in taches.items():
                gagnes, total, erreurs = tache.result()
                bas, haut = intervalle(gagnes, total)
                print(f"  {BOTS[b][0]:<16}{gagnes / total:7.1%}     {bas:.0%} a {haut:.0%}"
                      + (f"   ({erreurs} tours joues au hasard apres une erreur)"
                         if erreurs else ""), flush=True)
    finally:
        if showdown:
            showdown.terminate()
