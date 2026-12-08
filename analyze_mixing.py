"""Ou le melange est-il necessaire ? -> preuve empirique du caractere competitif.

Dans un MDP classique il existe toujours une politique optimale DETERMINISTE.
Dans un MDP competitif (jeu de Markov somme nulle) c'est faux : certains etats
exigent une politique mixte, sinon l'adversaire exploite la previsibilite.

Ce script mesure, etat par etat, la taille du support et l'entropie de la
politique d'equilibre, et affiche les etats les plus "melanges".
"""

import pickle
import numpy as np

import pursuit_game as pg

SUPPORT_TOL = 1e-4


def entropy(probs):
    p = np.asarray(probs, float)
    p = p[p > SUPPORT_TOL]
    return float(abs((-(p * np.log2(p)).sum())))  # abs : evite le "-0.00"


def summarize(policy, label):
    supports = np.array([(np.asarray(v) > SUPPORT_TOL).sum()
                         for v in policy.values()])
    entropies = np.array([entropy(v) for v in policy.values()])
    mixed = supports > 1
    print(f"\n--- {label} ---")
    print(f"  etats analyses          : {len(supports)}")
    print(f"  etats a politique mixte : {mixed.sum()} ({mixed.mean():.1%})")
    print(f"  support moyen           : {supports.mean():.2f} / {pg.NUM_ACTIONS}")
    print(f"  support max             : {supports.max()}")
    print(f"  entropie moyenne (bits) : {entropies.mean():.3f}")
    return entropies


def chebyshev(state_key):
    p = pg.index_to_cell(state_key[0])
    e = pg.index_to_cell(state_key[1])
    return max(abs(p[0] - e[0]), abs(p[1] - e[1]))


def mixing_by_distance(policy, label):
    """Le melange doit se concentrer la ou la capture se joue."""
    buckets = {}
    for key, probs in policy.items():
        d = chebyshev(key)
        buckets.setdefault(d, []).append(entropy(probs))
    print(f"\n  entropie de {label} selon la distance de Chebyshev :")
    for d in sorted(buckets):
        vals = buckets[d]
        bar = "#" * int(round(np.mean(vals) * 20))
        print(f"    d={d}  n={len(vals):4d}  H={np.mean(vals):.3f}  {bar}")


def show_top(policy, values, label, top=5):
    ranked = sorted(policy.items(), key=lambda kv: -entropy(kv[1]))[:top]
    print(f"\n  {top} etats les plus melanges pour {label} :")
    for key, probs in ranked:
        p, e = pg.index_to_cell(key[0]), pg.index_to_cell(key[1])
        mix = "  ".join(f"{pg._ACTION_NAMES[a]} {pr:.2f}"
                        for a, pr in enumerate(probs) if pr > SUPPORT_TOL)
        print(f"    P{p} E{e}  d={chebyshev(key)}  V={values[key]:+.3f}  H={entropy(probs):.2f}")
        print(f"        {mix}")


if __name__ == "__main__":
    with open("equilibrium.pkl", "rb") as fh:
        sol = pickle.load(fh)
    values, p0, p1 = sol["values"], sol["policy0"], sol["policy1"]

    print("=" * 62)
    print("Melange a l'equilibre : un MDP competitif n'admet pas toujours")
    print("de politique optimale deterministe.")
    print("=" * 62)

    summarize(p0, "Poursuivant (joueur 0)")
    mixing_by_distance(p0, "poursuivant")
    show_top(p0, values, "le poursuivant")

    summarize(p1, "Evadé (joueur 1)")
    mixing_by_distance(p1, "evadé")
    show_top(p1, values, "l'evadé")

    print("\nLecture : si l'entropie etait nulle partout, le jeu se reduirait")
    print("a deux MDP independants. Les etats a entropie elevee sont ceux ou")
    print("etre previsible coute cher.")
