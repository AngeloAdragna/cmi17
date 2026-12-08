"""Jeu Markovien competitif (competitive MDP / zero-sum stochastic game)
implemente comme jeu Python OpenSpiel.

Domaine : poursuite-evasion sur grille.
  - Joueur 0 = poursuivant  (veut rattraper, maximise)
  - Joueur 1 = evadé        (veut fuir, minimise)

Proprietes qui en font un *competitive MDP* au sens de Littman (1994) :
  - etat   : (position_poursuivant, position_evadé)
  - action : jointe et SIMULTANEE (pas de tour par tour -> pas de MDP simple)
  - transition stochastique : chaque joueur "glisse" avec proba SLIP et reste sur place
  - recompense : strictement somme nulle (r_1 = -r_0)

Enregistrement OpenSpiel : pyspiel.load_game("python_pursuit_evasion")
"""

import numpy as np
import pyspiel

# ---------------------------------------------------------------- parametres
NUM_ROWS = 5
NUM_COLS = 5
NUM_CELLS = NUM_ROWS * NUM_COLS
SLIP = 0.15          # proba qu'une action echoue (le joueur reste sur place)
STEP_COST = 0.02     # cout par pas de temps paye par le poursuivant
MAX_TURNS = 50       # horizon ; au-dela l'evadé gagne

# actions : 0 rester, 1 haut, 2 bas, 3 gauche, 4 droite
NUM_ACTIONS = 5
_ACTION_DELTAS = [(0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)]
_ACTION_NAMES = ["STAY", "UP", "DOWN", "LEFT", "RIGHT"]

# etats de depart (coins opposes)
_START_PURSUER = (0, 0)
_START_EVADER = (NUM_ROWS - 1, NUM_COLS - 1)


def move(cell, action):
    """Applique une action a une cellule (r, c). Sortie de grille = sur place."""
    dr, dc = _ACTION_DELTAS[action]
    r, c = cell[0] + dr, cell[1] + dc
    if 0 <= r < NUM_ROWS and 0 <= c < NUM_COLS:
        return (r, c)
    return cell


def cell_to_index(cell):
    return cell[0] * NUM_COLS + cell[1]


def index_to_cell(idx):
    return (idx // NUM_COLS, idx % NUM_COLS)


# --------------------------------------------------------- declaration du jeu
_GAME_TYPE = pyspiel.GameType(
    short_name="python_pursuit_evasion",
    long_name="Python Pursuit Evasion (competitive MDP)",
    dynamics=pyspiel.GameType.Dynamics.SIMULTANEOUS,
    chance_mode=pyspiel.GameType.ChanceMode.EXPLICIT_STOCHASTIC,
    information=pyspiel.GameType.Information.PERFECT_INFORMATION,
    utility=pyspiel.GameType.Utility.ZERO_SUM,
    reward_model=pyspiel.GameType.RewardModel.REWARDS,
    max_num_players=2,
    min_num_players=2,
    provides_information_state_string=True,
    provides_information_state_tensor=False,
    provides_observation_string=True,
    provides_observation_tensor=True,
    parameter_specification={},
)

_GAME_INFO = pyspiel.GameInfo(
    num_distinct_actions=NUM_ACTIONS,
    max_chance_outcomes=4,          # (glisse p0 ?) x (glisse p1 ?)
    num_players=2,
    min_utility=-(1.0 + STEP_COST * MAX_TURNS),
    max_utility=+(1.0 + STEP_COST * MAX_TURNS),
    utility_sum=0.0,
    max_game_length=2 * MAX_TURNS,  # 1 noeud joueurs + 1 noeud chance par tour
)


class PursuitEvasionGame(pyspiel.Game):
    """Le jeu en lui-meme (la 'fabrique' d'etats)."""

    def __init__(self, params=None):
        super().__init__(_GAME_TYPE, _GAME_INFO, params or dict())

    def new_initial_state(self):
        return PursuitEvasionState(self)

    def make_py_observer(self, iig_obs_type=None, params=None):
        return PursuitEvasionObserver(params)


class PursuitEvasionState(pyspiel.State):
    """Etat : positions des deux joueurs + compteur de tours."""

    def __init__(self, game):
        super().__init__(game)
        self._pursuer = _START_PURSUER
        self._evader = _START_EVADER
        self._turn = 0
        self._game_over = False
        self._captured = False
        self._pending = None          # actions jointes en attente du noeud chance
        self._rewards = [0.0, 0.0]    # recompense de la DERNIERE transition
        self._returns = [0.0, 0.0]    # cumul

    # ------------------------------------------------------- partie OpenSpiel
    def current_player(self):
        if self._game_over:
            return pyspiel.PlayerId.TERMINAL
        if self._pending is not None:
            return pyspiel.PlayerId.CHANCE
        return pyspiel.PlayerId.SIMULTANEOUS

    def _legal_actions(self, player):
        del player
        return list(range(NUM_ACTIONS))

    def chance_outcomes(self):
        """4 issues : (p0 bouge ?, p1 bouge ?), independantes."""
        assert self._pending is not None
        ok, slip = 1.0 - SLIP, SLIP
        return [
            (0, ok * ok),      # les deux bougent
            (1, slip * ok),    # p0 glisse
            (2, ok * slip),    # p1 glisse
            (3, slip * slip),  # les deux glissent
        ]

    def _apply_actions(self, actions):
        """Coups simultanes : on memorise, la resolution passe par le hasard."""
        self._pending = (int(actions[0]), int(actions[1]))

    def _apply_action(self, outcome):
        """Noeud de hasard : resout le mouvement et calcule la recompense."""
        a0, a1 = self._pending
        self._pending = None
        p0_slips = outcome in (1, 3)
        p1_slips = outcome in (2, 3)

        if not p0_slips:
            self._pursuer = move(self._pursuer, a0)
        if not p1_slips:
            self._evader = move(self._evader, a1)

        self._turn += 1
        r0 = -STEP_COST
        if self._pursuer == self._evader:
            self._captured = True
            self._game_over = True
            r0 += 1.0
        elif self._turn >= MAX_TURNS:
            self._game_over = True
            r0 += -1.0

        self._rewards = [r0, -r0]
        self._returns[0] += r0
        self._returns[1] -= r0

    def _action_to_string(self, player, action):
        who = "Poursuivant" if player == 0 else "Evadé"
        if player == pyspiel.PlayerId.CHANCE:
            return ["aucun glissement", "glissement p0", "glissement p1",
                    "double glissement"][action]
        return f"{who}:{_ACTION_NAMES[action]}"

    def is_terminal(self):
        return self._game_over

    def rewards(self):
        return list(self._rewards)

    def returns(self):
        return list(self._returns)

    def __str__(self):
        grid = [["." for _ in range(NUM_COLS)] for _ in range(NUM_ROWS)]
        if self._pursuer == self._evader:
            grid[self._pursuer[0]][self._pursuer[1]] = "X"
        else:
            grid[self._pursuer[0]][self._pursuer[1]] = "P"
            grid[self._evader[0]][self._evader[1]] = "E"
        head = f"tour={self._turn} P={self._pursuer} E={self._evader}"
        return head + "\n" + "\n".join(" ".join(row) for row in grid)

    # ---------------------------------------------------------- utilitaires
    def state_key(self):
        """Cle d'etat markovien utilisee par le solveur."""
        return (cell_to_index(self._pursuer), cell_to_index(self._evader))

    def captured(self):
        return self._captured


class PursuitEvasionObserver:
    """Observation tensorielle : 2 plans one-hot (poursuivant, evadé)."""

    def __init__(self, params=None):
        if params:
            raise ValueError(f"Parametres d'observation inconnus : {params}")
        self.tensor = np.zeros(2 * NUM_CELLS, np.float32)
        self.dict = {
            "observation": np.reshape(self.tensor, (2, NUM_ROWS, NUM_COLS))
        }

    def set_from(self, state, player):
        del player  # information parfaite : les deux voient la meme chose
        self.tensor.fill(0.0)
        obs = self.dict["observation"]
        obs[0][state._pursuer[0]][state._pursuer[1]] = 1.0
        obs[1][state._evader[0]][state._evader[1]] = 1.0

    def string_from(self, state, player):
        del player
        return str(state)


pyspiel.register_game(_GAME_TYPE, PursuitEvasionGame)
