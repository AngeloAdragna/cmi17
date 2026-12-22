"""Un bot Pokemon qui choisit ses coups avec OpenSpiel.

A chaque tour, les deux joueurs choisissent EN MEME TEMPS, comme dans
l'attrapeur-attrape. Le bot procede en trois etapes :

1. il liste ses coups et ceux que l'adversaire pourrait jouer ;
2. il remplit un tableau : pour chaque paire de coups, le vrai moteur de
   Showdown joue le tour (voir simulateur.js) et on note la position obtenue ;
3. OpenSpiel resout ce tableau (jeu a somme nulle) et donne la probabilite
   avec laquelle jouer chaque coup.

Le bot ne regarde qu'un seul tour en avant, et il ne triche pas : ce qu'il n'a
pas vu chez l'adversaire est tire au sort parmi les sets possibles. La strategie
est donc optimale pour le TABLEAU, pas pour le vrai combat.
"""

import asyncio
import json
import queue
import random
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pyspiel
from open_spiel.python.algorithms import lp_solver
from poke_env.battle import Move, MoveCategory, SideCondition
from poke_env.data import GenData
from poke_env.player import Player

DOSSIER = Path(__file__).resolve().parent
MONDES = 4              # sets adverses tires au sort pour chaque case du tableau
ERREUR_ADVERSE = 0.005  # infime : ne sert qu'a departager les coups a egalite
PIEGES = ("stealthrock", "spikes", "toxicspikes", "stickyweb")


# --- le moteur de Showdown --------------------------------------------------

class Simulateur:
    """Pose des questions a simulateur.js (un ou plusieurs processus Node)."""

    def __init__(self, processus=2):
        self.libres = queue.Queue()
        for _ in range(processus):
            self.libres.put(None)   # demarre au premier besoin

    def _demander(self, position):
        node = self.libres.get()
        try:
            if node is None or node.poll() is not None:
                node = subprocess.Popen(
                    [str(DOSSIER / "outils/node_modules/.bin/node"),
                     str(DOSSIER / "simulateur.js")],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            node.stdin.write(json.dumps(position) + "\n")
            node.stdin.flush()
            reponse = json.loads(node.stdout.readline() or '{"erreur": "Node s\'est arrete"}')
        finally:
            self.libres.put(node)
        if "erreur" in reponse:
            raise RuntimeError(reponse["erreur"])
        return reponse

    async def demander(self, position):
        return await asyncio.to_thread(self._demander, position)


SIMULATEUR = Simulateur()


# --- decrire la position ----------------------------------------------------

def simple(nom):
    return "".join(c for c in str(nom).lower() if c.isalnum())


def forme_actuelle(mon):
    """L'espece affichee. poke-env garde l'ancien nom apres une Mega-Evolution."""
    dex = GenData.from_gen(mon.gen).pokedex
    for suffixe in ("mega", "megax", "megay", "megaz"):
        fiche = dex.get(mon.base_species + suffixe)
        if fiche and fiche["baseStats"] == mon.base_stats:
            return mon.base_species + suffixe
    return mon.species


def genre(mon):
    return {"FEMALE": "F", "MALE": "M"}.get(mon.gender.name if mon.gender else "", "N")


def etat(mon, actif):
    """Ce que tout le monde voit d'un Pokemon."""
    infos = {"pv": 0 if mon.fainted else mon.current_hp_fraction,
             "statut": mon.status.name.lower() if mon.status and not mon.fainted else "",
             "compteur": mon.status_counter, "genre": genre(mon), "niveau": mon.level,
             "actif": actif}
    if actif:
        infos |= {"boosts": mon.boosts, "volatils": [simple(e.name) for e in mon.effects],
                  "protections": mon.protect_counter, "premierTour": mon.first_turn}
    return infos


def derniere_attaque(combat, role):
    """Derniere attaque du Pokemon adverse depuis son entree (objets Choix)."""
    for e in reversed(combat._replay_data):   # les messages publics du combat
        if len(e) > 3 and e[2].startswith(role):
            if e[1] in ("switch", "drag"):
                return None
            if e[1] == "move":
                return simple(e[3])
    return None


def decrire_position(combat):
    """Tout ce que le bot sait, et rien de plus. Le Pokemon actif vient en premier."""
    demande = sorted(combat.last_request["side"]["pokemon"], key=lambda p: not p["active"])
    miens = []
    for i, p in enumerate(demande):
        mon = combat.team[p["ident"]]
        pv, pv_max = (p["condition"].split()[0].split("/") + ["0"])[:2]
        miens.append(etat(mon, i == 0) | {
            "espece": simple(p["details"].split(",")[0]), "attaques": [simple(a) for a in p["moves"]],
            "objet": p["item"], "talent": p["baseAbility"],
            "stats": p["stats"] | {"hp": int(pv_max)}})

    actif = combat.opponent_active_pokemon
    autres = [m for m in combat.opponent_team.values() if m is not actif]
    siens = []
    for mon in ([actif] if actif else []) + autres:
        inconnu = mon.item == "unknown_item"
        siens.append(etat(mon, mon is actif) | {
            "espece": forme_actuelle(mon), "attaques": list(mon.moves),
            "objet": None if inconnu else (mon.item or ""), "talent": mon.ability})
    if actif:
        siens[0]["derniere"] = derniere_attaque(combat, combat.opponent_role)

    def reste(debut, duree=5):   # 8 tours avec l'objet adapte
        passe = combat.turn - debut
        return max(1, (duree if passe < duree else 8) - passe)

    def camp(conditions):
        cumul = (SideCondition.SPIKES, SideCondition.TOXIC_SPIKES)
        return {simple(c.name): n if c in cumul else reste(n, 4 if c.name == "TAILWIND" else 5)
                for c, n in conditions.items()}
    meteo = next(iter(combat.weather.items()), None)
    return {
        "moi": miens, "lui": siens[:6], "tour": combat.turn, "mondes": MONDES,
        "megaMoi": combat.used_mega_evolve, "megaLui": combat.opponent_used_mega_evolve,
        "campMoi": camp(combat.side_conditions), "campLui": camp(combat.opponent_side_conditions),
        "meteo": [simple(meteo[0].name), reste(meteo[1])] if meteo else None,
        "champs": [[simple(f.name), reste(t)] for f, t in combat.fields.items()],
    }, siens and ([actif] if actif else []) + autres, [combat.team[p["ident"]] for p in demande]


# --- le tableau du tour -----------------------------------------------------

@dataclass
class Coup:
    """Un coup possible : une attaque, ou un changement de Pokemon."""
    nom: str
    ordre: object        # Move ou Pokemon, pour poke-env
    simule: dict         # le meme coup, pour simulateur.js
    mega: bool = False


@dataclass
class Reflexion:
    """Ce que le bot a pense a un tour donne (affiche dans la page web)."""
    tour: int
    mes_coups: list
    coups_adverses: list
    tableau: list
    mes_probas: list
    probas_adverses: list
    valeur: float
    choisi: int
    actif: str = ""
    adversaire: str = ""
    infos_miens: list = field(default_factory=list)      # de quoi expliquer
    infos_adverses: list = field(default_factory=list)   # chaque coup
    plus_rapide: bool = False
    savoir: dict = field(default_factory=dict)           # objet, talent, Mega adverses


def resoudre(tableau):
    """Le coeur du bot : OpenSpiel resout le jeu a somme nulle du tour."""
    gains = np.asarray(tableau, dtype=float)
    # Sans cela, un bot qui s'attend a etre K.O. avant d'agir juge tous ses coups
    # egaux et en joue un au hasard, meme s'il en a un excellent.
    gains = ((1 - ERREUR_ADVERSE) * gains
             + ERREUR_ADVERSE * gains.mean(axis=1, keepdims=True))
    jeu = pyspiel.create_matrix_game(gains.tolist(), (-gains).tolist())
    p, q, valeur, _ = lp_solver.solve_zero_sum_matrix_game(jeu)

    def propre(x):
        x = np.clip(np.asarray(x, dtype=float).flatten(), 0, None)
        x[x < 1e-3] = 0
        return x / x.sum()
    return propre(p), propre(q), float(valeur)


def nom_attaque(attaque):
    return attaque.entry.get("name", attaque.id)   # "recharge" n'a pas de nom


def nom_pokemon(mon):
    return mon.base_species.capitalize() if mon else "?"


def decrire(simule, calcul, cible, entrant=None):
    """Les faits simples qui expliquent un coup, pour la page web."""
    if entrant:
        par = nom_attaque(Move(calcul["par"], gen=9)) if calcul["par"] else ""
        return {"genre": "changement", "pokemon": nom_pokemon(entrant),
                "pv": round(entrant.current_hp_fraction, 3), "subit": calcul["subit"], "par": par}
    a = Move(simule["id"], gen=9)
    infos = {"type": a.type.name.lower(), "mega": simule.get("mega", False),
             "chance": simule.get("chance", 1)}
    if a.category != MoveCategory.STATUS:
        return infos | {"genre": "attaque", "degats": calcul["degats"],
                        "ko": calcul["degats"] >= cible.current_hp_fraction,
                        "efficacite": calcul["efficacite"]}
    if a.id in PIEGES:
        effet = "pose un piège qui gêne les Pokémon entrants"
    elif a.heal:
        effet = "récupère des PV"
    elif a.status:
        effet = "inflige un problème de statut"
    elif a.self_boost or (a.boosts and a.target.name == "SELF"):
        effet = "augmente ses propres statistiques"
    else:
        effet = "effet spécial"
    return infos | {"genre": "statut", "effet": effet}


class BotOpenSpiel(Player):
    """Joue la strategie d'equilibre du tableau, calculee par OpenSpiel."""

    au_hasard = True   # tire son coup au sort selon les probabilites

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.reflexions = {}   # combat -> liste de Reflexion
        self.erreurs = 0

    @staticmethod
    def mes_coups(combat, equipe):
        coups = []
        for mega in (False, True) if combat.can_mega_evolve else (False,):
            coups += [Coup(nom_attaque(a) + (" + Méga" if mega else ""), a,
                           {"genre": "attaque", "id": a.id, "mega": mega}, mega)
                      for a in combat.available_moves]
        return coups + [Coup("→ " + nom_pokemon(m), m,
                             {"genre": "changement", "place": equipe.index(m)})
                        for m in combat.available_switches]

    async def choose_move(self, combat):
        try:
            return await self.reflechir(combat)
        except Exception:
            # Un cas imprevu ne doit pas bloquer le combat : on le signale et on joue.
            self.erreurs += 1
            self.logger.exception("Tour %s : coup au hasard", combat.turn)
            return self.choose_random_move(combat)

    async def reflechir(self, combat):
        moi, lui = combat.active_pokemon, combat.opponent_active_pokemon
        if not moi or not lui or any("priority" not in a.entry for a in combat.available_moves):
            return self.choose_random_move(combat)   # tour de recharge : aucun choix

        position, siens, equipe = decrire_position(combat)
        miens = self.mes_coups(combat, equipe)
        if len(miens) < 2 and (combat.force_switch or not combat.available_moves):
            return self.choose_random_move(combat)
        position["miens"] = [m.simule for m in miens]

        if combat.force_switch or not combat.available_moves:
            # Pas de choix simultane ici : on envoie le meilleur face-a-face.
            scores = (await SIMULATEUR.demander(position | {"remplacer": True}))["scores"]
            return self.create_order(miens[int(np.argmax(scores))].ordre)

        r = await SIMULATEUR.demander(position)
        tableau = r["tableau"]
        p, q, valeur = resoudre(tableau)
        i = self.tirer(p, tableau)
        if not self.au_hasard:
            p = np.eye(len(miens))[i]

        noms = [("→ " + nom_pokemon(siens[s["place"]])) if s["genre"] == "changement"
                else nom_attaque(Move(s["id"], gen=9)) + ("" if s["vue"] else " ?")
                for s in r["siens"]]
        self.reflexions.setdefault(combat.battle_tag, []).append(Reflexion(
            combat.turn, [m.nom for m in miens], noms, tableau,
            [round(float(x), 3) for x in p], [round(float(x), 3) for x in q],
            round(valeur, 3), i, nom_pokemon(moi), nom_pokemon(lui),
            [decrire(m.simule, c, lui, m.ordre if m.simule["genre"] == "changement" else None)
             for m, c in zip(miens, r["miens"])],
            [decrire(s, s, moi, siens[s["place"]] if s["genre"] == "changement" else None)
             for s in r["siens"]],
            r["plusRapide"], r["savoir"]))
        return self.create_order(miens[i].ordre, mega=miens[i].mega)

    def tirer(self, probas, tableau):
        return random.choices(range(len(probas)), weights=probas)[0]


class BotPrudent(BotOpenSpiel):
    """Meme tableau, sans hasard : le coup dont le pire resultat est le moins mauvais."""

    au_hasard = False

    def tirer(self, probas, tableau):
        return int(np.argmax([min(ligne) for ligne in tableau]))
