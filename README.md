# Competitive MDP avec OpenSpiel — mise en route WSL

> Pour debuter (macOS, Linux ou WSL) : suivez le [tutoriel pas a pas](TUTORIEL.md).

Jeu Markovien a somme nulle (poursuite-evasion, coups simultanes, transitions
stochastiques) implemente comme jeu Python OpenSpiel, plus un solveur minimax
exact pour valider le modele, et un outil d'analyse qui prouve que le jeu est
reellement competitif (certains etats n'admettent pas de politique optimale
deterministe).

## 1. Preparer WSL

OpenSpiel publie des wheels Linux pour **Python 3.9 a 3.12**. Si votre WSL est
en Python 3.13, creez un venv sur 3.12, sinon l'installation tentera une
compilation complete (30+ min).

Placez-vous **dans le dossier qui contient deja ces fichiers**
(`pursuit_game.py`, `requirements.txt`, etc. — pas besoin de `mkdir`, aucun
chemin fixe n'est impose, ce peut etre n'importe quel dossier) :

```bash
# dans WSL, depuis le dossier du projet
sudo apt update
sudo apt install -y python3.12 python3.12-venv python3.12-dev python3.12-tk build-essential

python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

`requirements.txt` liste les quatre dependances (`open_spiel`, `numpy`,
`scipy`, `absl-py`). Pour remettre l'environnement a niveau plus tard (par
exemple si ce fichier change), il suffit de relancer la derniere ligne,
`.venv` active :

```bash
pip install -r requirements.txt --upgrade
```

Verification :

```bash
python -c "import pyspiel; print(len(pyspiel.registered_names()), 'jeux charges')"
```

### Si le wheel n'existe pas pour votre version

```bash
sudo apt install -y cmake clang git
git clone https://github.com/google-deepmind/open_spiel.git
cd open_spiel
./install.sh
pip install -r requirements.txt
./open_spiel/scripts/build_and_run_tests.sh      # long
export PYTHONPATH=$PYTHONPATH:$PWD:$PWD/build/python
```

## 2. Les fichiers, ce qu'ils font et quand ils s'executent

| Fichier | Role | S'execute comment |
| --- | --- | --- |
| `pursuit_game.py` | Definit le competitive MDP lui-meme : la grille, les actions, les regles de deplacement et de capture, et l'enregistrement du jeu aupres d'OpenSpiel (`GameType`, `GameInfo`, `State`, `Observer`). | **Jamais directement.** C'est un module importe par les trois autres fichiers. Son dernier appel, `pyspiel.register_game(...)`, s'execute comme effet de bord des que le module est importe — c'est ce qui rend `"python_pursuit_evasion"` chargeable par `pyspiel.load_game(...)`. |
| `solve_minimax.py` | Calcule l'equilibre de Nash du jeu par iteration de valeur minimax (Shapley/Littman) : a chaque etat, resout un jeu matriciel 5x5 par programme lineaire. Sauvegarde le resultat. | `python solve_minimax.py` — a lancer en premier. Produit `equilibrium.pkl` (quelques minutes en grille 5x5 ; `Ctrl+C` et reduisez `NUM_ROWS`/`NUM_COLS` dans `pursuit_game.py` pour iterer plus vite). |
| `run_demo.py` | Verifie que le jeu respecte l'API OpenSpiel (noeud simultane, noeud de hasard, sommes de probabilites, tenseur d'observation), joue une trajectoire commentee avec l'equilibre, puis compare 4 appariements de politiques (equilibre vs aleatoire) pour verifier la garantie minimax. | `python run_demo.py` — a lancer apres `solve_minimax.py` (sinon s'arrete proprement en signalant `equilibrium.pkl absent`, apres avoir quand meme fait les controles d'API). |
| `analyze_mixing.py` | Mesure, etat par etat, le support et l'entropie des politiques d'equilibre, avec repartition selon la distance entre les deux joueurs. Sert a demontrer que le jeu est reellement competitif : un vrai MDP admettrait toujours une politique optimale deterministe, ce qui n'est pas le cas ici dans certains etats. | `python analyze_mixing.py` — a lancer apres `solve_minimax.py` (lit `equilibrium.pkl`). |
| `gui_app.py` | Interface tkinter : affiche la grille, joue des parties, et montre en direct la politique mixte (barres de probabilite par action) et la valeur `V(s)` de l'etat courant. Fonctionne meme sans `equilibrium.pkl` (bascule en mode aleatoire, badge orange). | `python gui_app.py`. Necessite un affichage graphique (X server sous WSL, voir §5 ci-dessous). |

## 3. Ordre d'execution recommande

```bash
python run_demo.py        # controles d'API seuls (rapide, equilibrium.pkl pas encore requis)
python solve_minimax.py   # calcule l'equilibre -> equilibrium.pkl (quelques minutes en 5x5)
python run_demo.py        # trajectoire commentee + evaluation complete
python analyze_mixing.py  # preuve du caractere competitif (melange des politiques)
```

## 4. Ce que fait chaque fichier, en detail

### `pursuit_game.py`
- Domaine : poursuivant (joueur 0, maximise) vs evadé (joueur 1, minimise) sur
  une grille 5x5, depart aux coins opposes.
- `Dynamics.SIMULTANEOUS` + `_apply_actions(actions)` : coups simultanes, pas
  de tour par tour — c'est ce qui en fait un jeu de Markov et non un MDP
  sequentiel. `current_player()` renvoie `PlayerId.SIMULTANEOUS`.
- `ChanceMode.EXPLICIT_STOCHASTIC` : apres les actions jointes, l'etat passe
  en noeud de hasard (`PlayerId.CHANCE`). `chance_outcomes()` enumere les 4
  issues possibles (qui glisse, qui ne glisse pas) avec leurs probabilites ;
  `_apply_action(outcome)` les resout.
- `Utility.ZERO_SUM` + `utility_sum=0.0` : recompense strictement opposee
  entre les deux joueurs, verifie par OpenSpiel.
- `RewardModel.REWARDS` : implemente `rewards()` (derniere transition) et
  `returns()` (cumul).

### `solve_minimax.py`
- `solve_matrix_game(payoff)` : resout un jeu matriciel a somme nulle via le
  solveur LP d'OpenSpiel (`lp_solver.solve_zero_sum_matrix_game`), avec repli
  scipy (`linprog`) si l'import echoue.
- `build_transition_model()` : precalcule, pour chaque (etat, action jointe),
  la liste des transitions possibles avec leurs probabilites et recompenses.
- `value_iteration()` : boucle `V(s) = val( Q(s, ., .) )` jusqu'a convergence
  (tolerance `1e-9`), puis extrait les politiques mixtes a l'equilibre pour
  chaque etat.
- Resultat ecrit dans `equilibrium.pkl` : `values`, `policy0`, `policy1`,
  `gamma`.

### `run_demo.py`
- `sanity_check()` : charge le jeu par son nom, verifie les proprietes de
  `GameInfo`, teste un noeud simultane puis un noeud de hasard, verifie le
  tenseur d'observation.
- `play_episode(...)` : joue une partie en echantillonnant dans les
  politiques mixtes (ou uniforme si aucune politique fournie), avec affichage
  optionnel de la grille a chaque tour.
- `evaluate(...)` : moyenne le gain et le taux de capture sur 2000 episodes,
  pour 4 appariements (equilibre/equilibre, equilibre/aleatoire,
  aleatoire/equilibre, aleatoire/aleatoire) — confirme que l'equilibre ne
  fait jamais moins bien que l'aleatoire, quel que soit l'adversaire.

### `analyze_mixing.py`
- `entropy(probs)` : entropie de Shannon (en bits) d'une politique mixte.
- `summarize(policy, label)` : proportion d'etats a politique mixte, taille
  moyenne/maximale du support, entropie moyenne.
- `mixing_by_distance(...)` : ventile l'entropie selon la distance de
  Chebyshev entre poursuivant et evadé — le melange doit se concentrer la ou
  la confrontation est proche.
- `show_top(...)` : affiche les etats les plus "melanges", avec la
  repartition de probabilite exacte entre actions.

## 5. `gui_app.py` — interface tkinter

Affiche la grille, deux modes d'observation (equilibre vs equilibre) et deux
modes de controle manuel au clavier :

| Mode | Controles |
| --- | --- |
| Equilibre vs Equilibre | Boutons "Pas" / "Auto" |
| Vous = Poursuivant | Fleches du clavier ; l'evadé joue l'equilibre |
| Vous = Evadé | Fleches du clavier ; le poursuivant joue l'equilibre |
| Vous vs Vous | Fleches = Poursuivant, `Z Q S D` = Evadé (AZERTY) |

Le panneau de droite affiche, pour l'etat courant, la politique mixte des
deux joueurs (une barre par action) et la valeur `V(s)` issue de
`equilibrium.pkl` — c'est la meme donnee que celle analysee par
`analyze_mixing.py`, mais lisible en direct pendant une partie.

**Tkinter necessite un affichage graphique.** `python3 -m tkinter` doit
ouvrir une petite fenetre de test ; sinon :

```bash
sudo apt install -y python3.12-tk
```

Sous WSL2 recent (Windows 11), WSLg fournit l'affichage par defaut, aucune
configuration supplementaire n'est necessaire. Sous WSL1 ou une version plus
ancienne, il faut un serveur X cote Windows (VcXsrv, par exemple) et
`export DISPLAY=:0` avant de lancer `python gui_app.py`.

## 6. Suites possibles

- Remplacer la planification exacte par du **minimax-Q en ligne** (Littman 94) :
  meme LP, mais Q appris par echantillonnage au lieu du modele.
- Passer aux algorithmes OpenSpiel sur votre jeu :
  `open_spiel.python.algorithms.tabular_qlearner`,
  `...nfsp`, `...psro_v2` (tous acceptent un jeu enregistre par son nom).
- Rendre le jeu a information imperfecte (champ de vision limite) : basculer
  `information` sur `IMPERFECT_INFORMATION` et implementer
  `information_state_string` / `information_state_tensor`. C'est le levier le
  plus efficace pour forcer un melange obligatoire sur une large partie de
  l'espace d'etats (actuellement seule une minorite d'etats a distance 1 en
  ont besoin, le bruit de transition explicite absorbant une partie de
  l'incertitude).
