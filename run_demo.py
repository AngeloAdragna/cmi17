"""Verification de l'integration OpenSpiel + evaluation de l'equilibre.

1. Verifie que le jeu est bien enregistre et conforme a l'API OpenSpiel.
2. Joue une trajectoire commentee.
3. Compare 4 appariements de politiques (equilibre vs aleatoire) pour montrer
   que la solution minimax est a la fois performante et non exploitable.
"""

import os
import pickle
import numpy as np
import pyspiel

import pursuit_game as pg   # l'import declenche register_game


def sanity_check():
    game = pyspiel.load_game("python_pursuit_evasion")
    print("Jeu charge :", game)
    print("  joueurs           :", game.num_players())
    print("  actions distinctes:", game.num_distinct_actions())
    print("  utilite min / max :", game.min_utility(), "/", game.max_utility())
    print("  somme des utilites:", game.utility_sum())
    print("  longueur max      :", game.max_game_length())

    state = game.new_initial_state()
    assert state.is_simultaneous_node(), "le noeud initial doit etre simultane"
    assert state.legal_actions(0) == list(range(pg.NUM_ACTIONS))
    state.apply_actions([1, 1])
    assert state.is_chance_node(), "apres les actions on doit avoir un noeud chance"
    probs = [p for _, p in state.chance_outcomes()]
    assert abs(sum(probs) - 1.0) < 1e-9, "les probas de hasard doivent sommer a 1"

    obs = game.make_py_observer()
    obs.set_from(game.new_initial_state(), 0)
    assert obs.tensor.sum() == 2.0, "deux positions one-hot attendues"
    print("  observation shape :", obs.dict["observation"].shape)
    print("Verifications API : OK\n")
    return game


def sample_action(policy, state_key, rng):
    """Tire une action depuis une politique mixte ; uniforme si absente."""
    if policy is None or state_key not in policy:
        return rng.integers(pg.NUM_ACTIONS)
    probs = np.asarray(policy[state_key], float)
    probs = np.clip(probs, 0, None)
    probs /= probs.sum()
    return rng.choice(pg.NUM_ACTIONS, p=probs)


def play_episode(game, policy0, policy1, rng, render=False):
    state = game.new_initial_state()
    while not state.is_terminal():
        if state.is_chance_node():
            outcomes, probs = zip(*state.chance_outcomes())
            state.apply_action(int(rng.choice(outcomes, p=np.asarray(probs))))
            if render:
                print(state, "\n")
        else:
            key = state.state_key()
            a0 = sample_action(policy0, key, rng)
            a1 = sample_action(policy1, key, rng)
            if render:
                print(f"-> {pg._ACTION_NAMES[a0]} / {pg._ACTION_NAMES[a1]}")
            state.apply_actions([int(a0), int(a1)])
    return state.returns()[0], state.captured()


def evaluate(game, policy0, policy1, episodes, seed):
    rng = np.random.default_rng(seed)
    scores, captures = [], 0
    for _ in range(episodes):
        ret, cap = play_episode(game, policy0, policy1, rng)
        scores.append(ret)
        captures += int(cap)
    return float(np.mean(scores)), captures / episodes


if __name__ == "__main__":
    game = sanity_check()

    if not os.path.exists("equilibrium.pkl"):
        print("equilibrium.pkl absent -> lancez d'abord : python solve_minimax.py")
        raise SystemExit(1)

    with open("equilibrium.pkl", "rb") as fh:
        sol = pickle.load(fh)
    eq0, eq1 = sol["policy0"], sol["policy1"]

    print("=== Trajectoire commentee (equilibre vs equilibre) ===")
    play_episode(game, eq0, eq1, np.random.default_rng(0), render=True)

    print("\n=== Evaluation sur 2000 episodes (gain du poursuivant) ===")
    print(f"{'poursuivant':<14}{'evadé':<14}{'gain moyen':>12}{'taux capture':>14}")
    matchups = [
        ("equilibre", "equilibre", eq0, eq1),
        ("equilibre", "aleatoire", eq0, None),
        ("aleatoire", "equilibre", None, eq1),
        ("aleatoire", "aleatoire", None, None),
    ]
    for name0, name1, p0, p1 in matchups:
        mean, cap = evaluate(game, p0, p1, episodes=2000, seed=42)
        print(f"{name0:<14}{name1:<14}{mean:>12.3f}{cap:>13.1%}")

    print("\nLecture : l'equilibre doit faire au moins aussi bien que l'aleatoire")
    print("contre n'importe quel adversaire -> c'est la garantie minimax.")
