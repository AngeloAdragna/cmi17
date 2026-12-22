# Pokémon × OpenSpiel

De vrais combats **Random Battle** de Pokémon Showdown, joués par un bot qui
choisit ses coups avec OpenSpiel. Ce dossier est indépendant du reste du projet :
il a son propre environnement Python et ses propres outils.

## Installer (une seule fois)

Il faut `python3.12`, `git` et `npm`. Compter environ 1 Go et quelques minutes.

```bash
cd pokemon
./installer.sh
```

Tout reste dans ce dossier (`.venv/`, `serveur/`, `outils/`), rien n'est changé
ailleurs. Ces trois dossiers sont ignorés par Git.

## Lancer

```bash
.venv/bin/python combat_web.py
```

Puis ouvrir http://127.0.0.1:8200. Le serveur Showdown local démarre tout seul.
Il faut Internet : les images et les animations viennent du site de Showdown.

- **Regarder deux bots** : le combat est animé à gauche, le raisonnement du bot
  s'affiche à droite, tour par tour.
- **Jouer contre le bot** : on clique sur ses coups. Le raisonnement du bot
  n'apparaît qu'une fois le tour joué.

## Comment le bot réfléchit

À chaque tour, les deux joueurs choisissent en même temps, comme dans
l'attrapeur-attrapé.

1. Le bot liste ses coups et ceux que l'adversaire pourrait jouer.
2. Il remplit un tableau : pour chaque paire de coups, une note estime qui sort
   gagnant du tour (PV perdus, K.O., qui menace qui ensuite).
3. OpenSpiel résout ce tableau et donne la probabilité de jouer chaque coup.

Tout tient dans la fonction `resoudre` de `bot.py` :

```python
jeu = pyspiel.create_matrix_game(gains, moins_gains)
p, q, valeur, _ = lp_solver.solve_zero_sum_matrix_game(jeu)
```

**Ce qu'OpenSpiel fait et ne fait pas.** Pokémon n'est pas un jeu d'OpenSpiel :
Showdown applique les règles, `poke-env` fait le lien avec Python, et OpenSpiel
résout le petit jeu de chaque tour. La stratégie est donc optimale pour le
tableau, pas pour le combat entier : le bot ne regarde qu'un tour en avant et ses
dégâts sont des estimations.

## Résultats

300 combats contre chaque adversaire (`.venv/bin/python comparer.py`, environ 2 min) :

| OpenSpiel contre | Victoires | Intervalle à 95 % |
| --- | --- | --- |
| Hasard | 98,7 % | 97 à 99 % |
| Puissance (toujours l'attaque la plus forte) | 89,0 % | 85 à 92 % |
| Heuristique (règles fournies par poke-env) | 70,3 % | 65 à 75 % |
| Prudent (même tableau, sans tirage au sort) | 49,7 % | 44 à 55 % |

La dernière ligne compte : face à « Prudent », tirer ses coups au sort n'apporte
pas d'avantage mesurable. Ce qui fait gagner ici, c'est surtout le tableau. Le
tirage au sort sert à ne pas être prévisible, or aucun de ces bots n'apprend à
prévoir les coups adverses.

## Fichiers

| Fichier | Rôle |
| --- | --- |
| `bot.py` | Le bot : estimation des dégâts, tableau, appel à OpenSpiel |
| `joueurs.py` | Liste des bots et démarrage du serveur local |
| `combat_web.py`, `combat_web.html` | La page web |
| `comparer.py` | Mesure les taux de victoire |
| `installer.sh`, `serveur.sh` | Installation, et lancement du serveur seul |

## En cas de problème

- **« Showdown n'est pas installé »** : lancer `./installer.sh`.
- **« Port 8200 indisponible »** : ajouter `--port 8201`.
- **Pas d'images** : vérifier la connexion Internet.
- Le bot joue seulement sur le serveur local, jamais sur le site public.
