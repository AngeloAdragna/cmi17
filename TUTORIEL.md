# Tutoriel : installer OpenSpiel et jouer à l'attrapeur-attrapé

À la fin, vous aurez installé OpenSpiel, vu la liste des jeux qui marchent
et fait tourner un cas concret : un poursuivant et un évadé sur une grille 5x5.

**Temps à prévoir :** quelques minutes. L'équilibre est déjà calculé dans le dépôt.

## 1. Installer

Il faut Python 3.12. Placez-vous dans le dossier du projet, puis suivez votre système.

**macOS (Homebrew)**

```bash
brew install python@3.12 python-tk@3.12
```

**Linux ou Windows (WSL)**

```bash
sudo apt update && sudo apt install -y python3.12 python3.12-venv python3.12-tk
```

**Ensuite, partout**

```bash
python3.12 -m venv .venv
```

```bash
.venv/bin/python -m pip install -r requirements.txt
```

> Ce tuto écrit toujours `.venv/bin/python` et jamais `python`. Si votre shell a
> un alias `python`, il passe avant l'environnement virtuel, même activé, et
> vous obtenez `No module named 'pyspiel'`.

**Vérifier**

```bash
.venv/bin/python lister_jeux.py --cherche pursuit
```

Résultat attendu :

```text
Coups simultanes, plusieurs tours (1)
  python_pursuit_evasion              Python Pursuit Evasion (competitive MDP)

Total : 1 jeux
```

## 2. Voir les jeux présents

```bash
.venv/bin/python lister_jeux.py
```

Pour filtrer, ajoutez `--simultanes` ou `--cherche poker`.

**144 jeux existent, 129 marchent directement.** Ces 129 jeux vont au bout de trois
parties complètes, jouées au hasard, juste en donnant leur nom. Pour refaire le test
(environ une minute) :

```bash
.venv/bin/python tester_jeux.py
```

Les 15 autres marchent aussi, avec un réglage : 12 demandent des paramètres, 2 jeux à
champ moyen demandent une population, et `crossword` utilise un autre format de coups.

Ce test montre qu'un jeu tourne, pas que ses règles sont exactes. La
[documentation officielle](https://github.com/google-deepmind/open_spiel/blob/v2.0.2/docs/games.md)
cite 99 jeux : 37 notés « testés à fond » et 62 « peu testés ».

Ces jeux ressemblent le plus au nôtre (coups simultanés, plusieurs tours) :

| Jeu | Principe |
| --- | --- |
| `python_pursuit_evasion` | Attrapeur-attrapé. **C'est le cas concret de ce tuto, défini dans ce dépôt.** |
| `markov_soccer` | Football à un contre un sur une grille : prendre la balle et marquer |
| `laser_tag` | Se déplacer, s'orienter et toucher l'adversaire au laser |
| `capture_the_flag` | Prendre le drapeau adverse |
| `goofspiel` | Enchères simultanées avec des cartes |

<details>
<summary>Les 129 jeux qui marchent directement (OpenSpiel 2.0.2)</summary>

**Coups simultanes, plusieurs tours (11)**

`capture_the_flag`, `coop_box_pushing`, `goofspiel`, `laser_tag`, `markov_soccer`, `oshi_zumo`, `pathfinding`, `python_dynamic_routing`, `python_iterated_prisoners_dilemma`, `python_pursuit_evasion`, `snake`

**Coups simultanes, un seul tour (jeux matriciels...) (12)**

`blotto`, `matching_pennies_3p`, `matrix_bos`, `matrix_brps`, `matrix_cd`, `matrix_coordination`, `matrix_mp`, `matrix_pd`, `matrix_rps`, `matrix_rpsw`, `matrix_sh`, `matrix_shapleys_game`

**Tour par tour, information parfaite (39)**

`amazons`, `antichess`, `backgammon`, `banqi`, `breakthrough`, `checkers`, `chess`, `chinese_checkers`, `clobber`, `connect_four`, `crazyhouse`, `cursor_go`, `dots_and_boxes`, `einstein_wurfelt_nicht`, `go`, `gomoku`, `havannah`, `hex`, `hive`, `lines_of_action`, `maedn`, `mancala`, `mnk`, `nim`, `nine_mens_morris`, `othello`, `oware`, `pentago`, `pig`, `python_ant_foraging`, `python_tic_tac_toe`, `quoridor`, `shogi`, `tic_tac_toe`, `twixt`, `ultimate_tic_tac_toe`, `xiangqi`, `y`, `yacht`

**Tour par tour, information imparfaite (48)**

`bargaining`, `battleship`, `bridge`, `bridge_uncontested_bidding`, `chat_game`, `coin_game`, `colored_trails`, `coordinated_mp`, `crazy_eights`, `cribbage`, `dark_chess`, `dark_hex`, `dark_hex_ir`, `dou_dizhu`, `euchre`, `first_sealed_auction`, `gin_rummy`, `go_fish`, `hanabi`, `hearts`, `kriegspiel`, `kuhn_poker`, `latent_ttt`, `leduc_poker`, `lewis_signaling`, `liars_dice`, `liars_dice_ir`, `negotiation`, `oh_hell`, `phantom_go`, `phantom_ttt`, `phantom_ttt_ir`, `python_block_dominoes`, `python_kuhn_poker`, `python_liars_poker`, `python_team_dominoes`, `rbc`, `repeated_leduc_poker`, `sheriff`, `skat`, `social_deduction`, `spades`, `tarok`, `tiny_bridge_2p`, `tiny_bridge_4p`, `tiny_hanabi`, `trade_comm`, `universal_poker`

**Un seul joueur (9)**

`2048`, `blackjack`, `catch`, `cliff_walking`, `deep_sea`, `morpion_solitaire`, `python_hangman`, `solitaire`, `stones_and_gems`

**Champ moyen (mean field) (9)**

`mean_field_lin_quad`, `mean_field_nfg`, `mfg_crowd_modelling`, `mfg_crowd_modelling_2d`, `mfg_dynamic_routing`, `mfg_garnet`, `python_mfg_crowd_modelling`, `python_mfg_dynamic_routing`, `python_mfg_periodic_aversion`

**Jeu transformé (1)**

`coop_to_1p`

</details>

OpenSpiel fournit les règles de ces jeux, pas une interface graphique pour chacun.
L'interface de ce dépôt ne fonctionne qu'avec l'attrapeur-attrapé.

## 3. Cas concret : l'attrapeur-attrapé

**Les règles**

- Le poursuivant `P` part en haut à gauche, l'évadé `E` en bas à droite.
- À chaque tour, les deux choisissent **en même temps** : rester, haut, bas, gauche ou droite.
- Chaque joueur a 15 % de chances de glisser et de rester sur place.
- `P` gagne s'il arrive sur la case de `E`. `E` gagne s'il tient 50 tours.

### Étape 1 : jouer un tour en Python

```bash
.venv/bin/python - <<'EOF'
import random
import pyspiel
import pursuit_game  # enregistre le jeu dans OpenSpiel

random.seed(0)
jeu = pyspiel.load_game("python_pursuit_evasion")
etat = jeu.new_initial_state()
print(etat)

etat.apply_actions([4, 1])  # P va a droite, E va en haut, en meme temps

issues, probas = zip(*etat.chance_outcomes())  # qui glisse ?
etat.apply_action(random.choices(issues, probas)[0])
print(etat)
EOF
```

Avec cette graine, `E` monte d'une case mais `P` ne bouge pas : il a glissé.

Tous les jeux OpenSpiel suivent ce schéma : charger le jeu, créer un état, appliquer des actions.

### Étape 2 : regarder deux joueurs optimaux s'affronter

```bash
.venv/bin/python run_demo.py
```

Le script affiche une partie complète, puis le bilan de 2 000 parties par affiche :

| Poursuivant | Évadé | Gain moyen de P | Captures |
| --- | --- | ---: | ---: |
| équilibre | équilibre | 0,468 | 94,7 % |
| équilibre | aléatoire | 0,817 | 100,0 % |
| aléatoire | équilibre | -1,973 | 1,1 % |
| aléatoire | aléatoire | -0,739 | 51,8 % |

Un évadé qui joue bien échappe presque toujours à un poursuivant qui joue au hasard.
Face à un poursuivant optimal, il finit pris dans environ 95 % des parties.

### Étape 3 : jouer vous-même

Le même jeu se joue de trois façons. Les règles restent dans `pursuit_game.py`.

**Dans le terminal** : tapez le numéro d'un coup, ou `q` pour quitter.

```bash
.venv/bin/python jouer_terminal.py
```

Le script gère aussi d'autres jeux à 2 joueurs, par exemple le morpion :

```bash
.venv/bin/python jouer_terminal.py --jeu tic_tac_toe
```

**Dans le navigateur** : ouvrez ensuite http://127.0.0.1:8000. `Ctrl+C` arrête le serveur.

```bash
.venv/bin/python jouer_web.py
```

**Dans une fenêtre** : elle demande Tkinter, installé à l'étape 1.

```bash
.venv/bin/python gui_app.py
```

1. Choisissez « Equilibre vs Vous = Evadé (fleches) ».
2. Déplacez-vous avec les flèches ; la barre d'espace permet de rester sur place.
3. Essayez de tenir 50 tours.

Les barres à droite montrent avec quelle probabilité l'équilibre joue chaque action.

**Dans un notebook** : il réunit les trois façons de jouer et compare des algorithmes.

```bash
.venv/bin/python -m notebook jouer_openspiel.ipynb
```

### Étape 4 : comprendre pourquoi il faut parfois bluffer

```bash
.venv/bin/python analyze_mixing.py
```

Exemple tiré du résultat : `P` est au centre et `E` dans le coin en haut à gauche.
Le poursuivant joue haut ou gauche, à 50 % chacun. S'il choisissait toujours la
même direction, l'évadé pourrait l'anticiper. Cela concerne 20 états sur 600 pour
le poursuivant : ailleurs, une seule action suffit.

## 4. Aller plus loin

**Changer les règles.** Modifiez `SLIP` (glissade) dans `pursuit_game.py`, puis
recalculez l'équilibre. Comptez environ 3 minutes sur un Mac Apple Silicon.
La commande remplace `equilibrium.pkl`.

```bash
.venv/bin/python solve_minimax.py
```

**Essayer un autre jeu.** `markov_soccer` est la suite logique. Voici une position de départ :

```bash
.venv/bin/python - <<'EOF'
import pyspiel

etat = pyspiel.load_game("markov_soccer").new_initial_state()
etat.apply_action(etat.chance_outcomes()[0][0])  # tirage de la position de la balle
print(etat)
print([etat.action_to_string(0, a) for a in etat.legal_actions(0)])
EOF
```

## En cas de problème

| Message | Solution |
| --- | --- |
| `No module named 'pyspiel'` | Lancez avec `.venv/bin/python`, pas `python` |
| `No module named '_tkinter'` | macOS : `brew install python-tk@3.12`. Linux/WSL : `sudo apt install python3.12-tk` |
| `equilibrium.pkl absent` | `.venv/bin/python solve_minimax.py` |
| `no display name` (WSL) | Voir la section 5 du [README](README.md) |
