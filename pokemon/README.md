# Pokémon × OpenSpiel

De vrais combats **Champions Random Battle** de Pokémon Showdown, joués par un bot
qui choisit ses coups avec OpenSpiel. Les équipes sont tirées au sort, tout le monde
est au niveau 50, et chaque équipe peut avoir une **Méga-Évolution** (pas de Téracristal). Ce dossier est indépendant du reste du projet :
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
Il faut Internet : les images, les animations et les noms français viennent du
site de Showdown.

- **Regarder deux bots (IA contre IA)** : on choisit les deux IA, y compris
  OpenSpiel contre OpenSpiel. « Enchaîner les combats » compte les victoires.
- **Jouer contre une IA** : on clique sur ses coups, décrits en français. Les fiches
  montrent talents, objets et stats ; chez l'adversaire, seulement ce qui est connu.
  Le raisonnement de l'IA n'apparaît qu'une fois le tour joué.

À droite, l'IA explique son choix à chaque tour : pourquoi ce coup, entre quels
coups elle hésitait, ce qu'elle attendait de l'adversaire et ce qu'il a vraiment
joué. Le tableau complet se déplie en bas. Seules OpenSpiel et Prudent remplissent
un tableau ; les autres IA suivent des règles fixes.

## Comment le bot réfléchit

À chaque tour, les deux joueurs choisissent en même temps, comme dans
l'attrapeur-attrapé.

1. Le bot liste ses coups et ceux que l'adversaire pourrait jouer.
2. Il remplit un tableau : pour chaque paire de coups, le **vrai moteur de Showdown**
   joue le tour (`simulateur.js`), puis une note dit ce que vaut la position obtenue
   (PV, K.O., statuts, pièges, qui menace qui ensuite).
3. OpenSpiel résout ce tableau et donne la probabilité de jouer chaque coup.

Talents, objets, météo, statuts, priorités et Méga-Évolution sont donc appliqués par
les vraies règles, pas par une approximation écrite à la main.

**Le bot ne triche pas.** Il connaît toute son équipe, mais chez l'adversaire il ne
sait que ce qui a été révélé. Pour le reste, il tire au sort des sets possibles avec
le générateur public du format, en ne gardant que ceux qui collent avec ce qu'il a vu
(attaques, objet, talent). La page affiche ce qu'il a vu et ce qu'il suppose.

L'appel à OpenSpiel tient dans la fonction `resoudre` de `bot.py` :

```python
jeu = pyspiel.create_matrix_game(gains, moins_gains)
p, q, valeur, _ = lp_solver.solve_zero_sum_matrix_game(jeu)
```

**Ce qu'OpenSpiel fait et ne fait pas.** Pokémon n'est pas un jeu d'OpenSpiel :
Showdown applique les règles, `poke-env` fait le lien avec Python, et OpenSpiel
résout le petit jeu de chaque tour. La stratégie est donc optimale pour le
tableau, pas pour le combat entier : le bot ne regarde qu'un tour en avant, la note
d'une position reste une estimation, et il ne tire que 4 sets adverses par case.

## Résultats

Au format Champions, niveau 50, 100 combats :

| OpenSpiel contre | Victoires | Intervalle à 95 % |
| --- | --- | --- |
| Heuristique (règles fournies par poke-env) | 78 % | 69 à 85 % |

La version précédente du bot, qui estimait les dégâts avec des formules écrites à la
main, gagnait 59 % de ses combats contre Heuristique dans les mêmes conditions
(300 combats). Heuristique et Puissance font la Méga-Évolution dès que possible.

Pour mesurer les quatre adversaires : `.venv/bin/python comparer.py`. C'est long
(plus de 10 minutes) ; `--combats 20` va plus vite, avec moins de précision.

## Fichiers

| Fichier | Rôle |
| --- | --- |
| `bot.py` | Le bot : ce qu'il sait du combat, appel à OpenSpiel, choix du coup |
| `simulateur.js` | Remplit le tableau en jouant chaque paire de coups avec le moteur de Showdown |
| `joueurs.py` | Liste des bots et démarrage du serveur local |
| `combat_web.py`, `combat_web.html` | La page web |
| `comparer.py` | Mesure les taux de victoire |
| `installer.sh`, `serveur.sh` | Installation, et lancement du serveur seul |

## En cas de problème

- **« Showdown n'est pas installé »** : lancer `./installer.sh`.
- **« Port 8200 indisponible »** : ajouter `--port 8201`.
- **Pas d'images** : vérifier la connexion Internet.
- Le bot joue seulement sur le serveur local, jamais sur le site public.
