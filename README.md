# Competitive MDP avec OpenSpiel

Jeu Markovien a somme nulle (poursuite-evasion, coups simultanes, transitions
stochastiques) implemente comme jeu Python OpenSpiel, plus un solveur minimax
exact pour valider le modele.

## 1. Preparer WSL

OpenSpiel publie des wheels Linux pour **Python 3.9 a 3.12**. Si votre WSL est
en Python 3.13, creez un venv sur 3.12, sinon l'installation tentera une
compilation complete (30+ min).

```bash
# dans WSL
sudo apt update
sudo apt install -y python3.12 python3.12-venv python3.12-dev build-essential

mkdir -p ~/projects/competitive_mdp && cd ~/projects/competitive_mdp
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install open_spiel numpy scipy absl-py
```

Verification :

```bash
python -c "import pyspiel; print(len(pyspiel.registered_names()), 'jeux charges')"
```

## 2. Lancer

Copiez les trois fichiers `.py` dans le dossier du venv, puis :

```bash
python solve_minimax.py    # iteration de valeur minimax -> equilibrium.pkl
python run_demo.py         # verifications API + trajectoire + evaluation
```

`solve_minimax.py` resout 625 etats x un LP 5x5 par iteration : comptez
quelques minutes selon la machine. Reduisez `NUM_ROWS`/`NUM_COLS` dans
`pursuit_game.py` pour iterer plus vite pendant le developpement.

## 3. Ce que fait chaque fichier

| Fichier | Role |
| --- | --- |
| `pursuit_game.py` | Le competitive MDP : `GameType`, `GameInfo`, `State`, `Observer`, puis `pyspiel.register_game`. |
| `solve_minimax.py` | Iteration de valeur minimax (Shapley/Littman) : a chaque etat, un jeu matriciel somme nulle resolu par LP. |
| `run_demo.py` | Controles de conformite API, trajectoire commentee, comparaison equilibre / aleatoire. |

## 4. Les points qui comptent dans l'API OpenSpiel

- `Dynamics.SIMULTANEOUS` + `_apply_actions(actions)` : c'est ce qui en fait un
  jeu de Markov et non un MDP sequentiel. `current_player()` renvoie
  `PlayerId.SIMULTANEOUS`.
- `ChanceMode.EXPLICIT_STOCHASTIC` : apres les actions jointes, l'etat passe en
  noeud de hasard (`PlayerId.CHANCE`), `chance_outcomes()` enumere les issues
  avec leurs probabilites, `_apply_action(outcome)` les resout. C'est le
  patron propre pour une transition stochastique.
- `Utility.ZERO_SUM` + `utility_sum=0.0` : OpenSpiel verifie la coherence ;
  tout ecart fera echouer les tests du framework.
- `RewardModel.REWARDS` impose d'implementer **a la fois** `rewards()`
  (derniere transition) et `returns()` (cumul).
- `min_utility` / `max_utility` / `max_game_length` doivent reellement borner
  le jeu, sinon certains algorithmes d'OpenSpiel divergent.

## 5. Suites possibles

- Remplacer la planification exacte par du **minimax-Q en ligne** (Littman 94) :
  meme LP, mais Q appris par echantillonnage au lieu du modele.
- Passer aux algorithmes OpenSpiel sur votre jeu :
  `open_spiel.python.algorithms.tabular_qlearner`,
  `...nfsp`, `...psro_v2` (tous acceptent un jeu enregistre par son nom).
- Rendre le jeu a information imperfecte (champ de vision limite) : basculer
  `information` sur `IMPERFECT_INFORMATION` et implementer
  `information_state_string` / `information_state_tensor`.
