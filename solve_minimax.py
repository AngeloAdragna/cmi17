"""Resolution exacte du competitive MDP par iteration de valeur minimax
(Shapley 1953 / Littman 1994, variante 'planification' : modele connu).

A chaque etat s on resout un jeu matriciel a somme nulle 5x5 :

    Q(s, a0, a1) = E_{s'} [ r0(s, a, s') + gamma * V(s') ]
    V(s)         = val( Q(s, ., .) )          <- valeur minimax du jeu matriciel

Les politiques optimales sont MIXTES (strategies de Nash du jeu matriciel),
ce qui est exactement ce qui distingue un competitive MDP d'un MDP classique :
une politique deterministe est exploitable.
"""

import itertools
import numpy as np

import pursuit_game as pg

GAMMA = 0.95
TOL = 1e-9
MAX_ITERS = 2000


# ------------------------------------------------------- solveur jeu matriciel
def solve_matrix_game(payoff):
    """Equilibre d'un jeu matriciel a somme nulle.

    payoff[i][j] = gain du joueur ligne (maximisant).
    Retourne (politique_ligne, politique_colonne, valeur).
    Utilise le solveur LP d'OpenSpiel, avec repli scipy.
    """
    try:
        import pyspiel
        from open_spiel.python.algorithms import lp_solver
        game = pyspiel.create_matrix_game(payoff.tolist(), (-payoff).tolist())
        p0, p1, v0, _ = lp_solver.solve_zero_sum_matrix_game(game)
        return np.asarray(p0, float).ravel(), np.asarray(p1, float).ravel(), float(v0)
    except Exception:
        return _solve_matrix_game_scipy(payoff)


def _solve_matrix_game_scipy(payoff):
    """Repli : programme lineaire classique du jeu a somme nulle.

    max_{x, v} v  s.c.  x^T A >= v (toutes colonnes), sum x = 1, x >= 0
    """
    from scipy.optimize import linprog

    m, n = payoff.shape
    shift = payoff.min() - 1.0          # rend tous les gains > 0
    a = payoff - shift

    # variables = [x_1..x_m, v] ; on minimise -v
    c = np.zeros(m + 1)
    c[-1] = -1.0
    # -(x^T A)_j + v <= 0 pour chaque colonne j
    a_ub = np.hstack([-a.T, np.ones((n, 1))])
    b_ub = np.zeros(n)
    a_eq = np.zeros((1, m + 1))
    a_eq[0, :m] = 1.0
    b_eq = np.array([1.0])
    bounds = [(0, None)] * m + [(None, None)]

    res = linprog(c, A_ub=a_ub, b_ub=b_ub, A_eq=a_eq, b_eq=b_eq,
                  bounds=bounds, method="highs")
    if not res.success:
        raise RuntimeError(f"LP ligne echoue : {res.message}")
    x = np.clip(res.x[:m], 0, None)
    x /= x.sum()
    value = res.x[-1] + shift

    # politique colonne = dual du meme LP, resolu symetriquement
    c2 = np.zeros(n + 1)
    c2[-1] = 1.0
    a_ub2 = np.hstack([a, -np.ones((m, 1))])
    b_ub2 = np.zeros(m)
    a_eq2 = np.zeros((1, n + 1))
    a_eq2[0, :n] = 1.0
    res2 = linprog(c2, A_ub=a_ub2, b_ub=b_ub2, A_eq=a_eq2, b_eq=b_eq,
                   bounds=[(0, None)] * n + [(None, None)], method="highs")
    if not res2.success:
        raise RuntimeError(f"LP colonne echoue : {res2.message}")
    y = np.clip(res2.x[:n], 0, None)
    y /= y.sum()
    return x, y, value


# --------------------------------------------------------------- modele du MDP
def build_transition_model():
    """Precalcule, pour chaque (etat, action jointe), la liste
    (proba, etat_suivant, recompense_j0, terminal)."""
    states = [(p, e) for p in range(pg.NUM_CELLS) for e in range(pg.NUM_CELLS)]
    ok, slip = 1.0 - pg.SLIP, pg.SLIP
    outcomes = [(False, False, ok * ok), (True, False, slip * ok),
                (False, True, ok * slip), (True, True, slip * slip)]

    model = {}
    for s in states:
        if s[0] == s[1]:
            continue                      # etat absorbant (capture deja faite)
        pcell, ecell = pg.index_to_cell(s[0]), pg.index_to_cell(s[1])
        for a0, a1 in itertools.product(range(pg.NUM_ACTIONS), repeat=2):
            trans = []
            for p_slips, e_slips, prob in outcomes:
                np_ = pcell if p_slips else pg.move(pcell, a0)
                ne_ = ecell if e_slips else pg.move(ecell, a1)
                nxt = (pg.cell_to_index(np_), pg.cell_to_index(ne_))
                captured = np_ == ne_
                reward = -pg.STEP_COST + (1.0 if captured else 0.0)
                trans.append((prob, nxt, reward, captured))
            model[(s, a0, a1)] = trans
    return states, model


# ------------------------------------------------------ iteration de valeur
def value_iteration(verbose=True):
    states, model = build_transition_model()
    active = [s for s in states if s[0] != s[1]]
    values = {s: 0.0 for s in states}      # V = 0 sur les etats absorbants

    for it in range(MAX_ITERS):
        delta = 0.0
        new_values = dict(values)
        for s in active:
            q = np.zeros((pg.NUM_ACTIONS, pg.NUM_ACTIONS))
            for a0 in range(pg.NUM_ACTIONS):
                for a1 in range(pg.NUM_ACTIONS):
                    acc = 0.0
                    for prob, nxt, reward, captured in model[(s, a0, a1)]:
                        future = 0.0 if captured else GAMMA * values[nxt]
                        acc += prob * (reward + future)
                    q[a0, a1] = acc
            _, _, v = solve_matrix_game(q)
            delta = max(delta, abs(v - values[s]))
            new_values[s] = v
        values = new_values
        if verbose and (it % 10 == 0 or delta < TOL):
            print(f"  iteration {it:4d}   delta = {delta:.3e}")
        if delta < TOL:
            break

    # extraction des politiques mixtes a l'equilibre
    policy0, policy1 = {}, {}
    for s in active:
        q = np.zeros((pg.NUM_ACTIONS, pg.NUM_ACTIONS))
        for a0 in range(pg.NUM_ACTIONS):
            for a1 in range(pg.NUM_ACTIONS):
                acc = 0.0
                for prob, nxt, reward, captured in model[(s, a0, a1)]:
                    future = 0.0 if captured else GAMMA * values[nxt]
                    acc += prob * (reward + future)
                q[a0, a1] = acc
        x, y, _ = solve_matrix_game(q)
        policy0[s], policy1[s] = x, y

    return values, policy0, policy1


if __name__ == "__main__":
    import pickle
    print("Iteration de valeur minimax (gamma =", GAMMA, ")")
    values, policy0, policy1 = value_iteration()

    start = (pg.cell_to_index((0, 0)),
             pg.cell_to_index((pg.NUM_ROWS - 1, pg.NUM_COLS - 1)))
    print(f"\nValeur de l'etat initial pour le poursuivant : {values[start]:+.4f}")
    print("Politique mixte du poursuivant a l'etat initial :")
    for a, p in enumerate(policy0[start]):
        if p > 1e-6:
            print(f"   {pg._ACTION_NAMES[a]:<6} {p:.3f}")

    with open("equilibrium.pkl", "wb") as fh:
        pickle.dump({"values": values, "policy0": policy0,
                     "policy1": policy1, "gamma": GAMMA}, fh)
    print("\nEquilibre sauvegarde dans equilibrium.pkl")
