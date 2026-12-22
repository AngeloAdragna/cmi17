"""Un bot Pokemon qui choisit ses coups avec OpenSpiel.

A chaque tour, les deux joueurs choisissent EN MEME TEMPS, comme dans
l'attrapeur-attrape. Le bot procede en trois etapes :

1. il liste ses coups et ceux que l'adversaire pourrait jouer ;
2. il remplit un tableau : pour chaque paire de coups, qui en sort gagnant ?
3. OpenSpiel resout ce tableau (jeu a somme nulle) et donne la probabilite
   avec laquelle jouer chaque coup.

Le bot ne regarde qu'un seul tour en avant et ses degats sont des estimations :
la strategie est optimale pour le TABLEAU, pas pour le vrai combat.
"""

import json
import math
import random
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
import pyspiel
from open_spiel.python.algorithms import lp_solver
from poke_env.battle import (
    Move, MoveCategory, Pokemon, PokemonType, SideCondition, Status)
from poke_env.player import Player

DOSSIER = Path(__file__).resolve().parent
SETS = DOSSIER / "serveur/data/random-battles/gen9/sets.json"

POIDS_POSITION = 0.35   # importance du face-a-face apres le tour
BONUS_KO = 0.25         # mettre K.O. vaut plus que les PV retires
PIEGES = {
    "stealthrock": SideCondition.STEALTH_ROCK,
    "spikes": SideCondition.SPIKES,
    "toxicspikes": SideCondition.TOXIC_SPIKES,
    "stickyweb": SideCondition.STICKY_WEB,
}


# --- ce que l'adversaire peut avoir -----------------------------------------

@lru_cache
def tous_les_sets():
    """Les attaques possibles de chaque Pokemon en Random Battle (publiques)."""
    return json.loads(SETS.read_text())


def identifiant(nom):
    return "".join(c for c in nom.lower() if c.isalnum())


def attaques_possibles(mon):
    """Attaques deja vues, plus celles des sets compatibles avec elles."""
    vues = set(mon.moves)
    if len(vues) >= 4:
        return list(mon.moves.values())
    fiche = tous_les_sets().get(mon.species) or tous_les_sets().get(mon.base_species)
    noms = set()
    if fiche:
        listes = [{identifiant(a) for a in s["movepool"]} for s in fiche["sets"]]
        compatibles = [l for l in listes if vues <= l] or listes
        noms = set().union(*compatibles) - vues
    return list(mon.moves.values()) + [Move(n, gen=9) for n in sorted(noms)]


# --- estimation des degats --------------------------------------------------

def stat(mon, nom):
    """Vraie statistique si on la connait, sinon celle d'un Random Battle."""
    valeur = (mon.stats or {}).get(nom)
    if not valeur:
        base = mon.base_stats[nom]
        valeur = (2 * base + 31 + 21) * mon.level // 100 + (
            mon.level + 10 if nom == "hp" else 5)
    if nom != "hp":
        cran = mon.boosts.get(nom, 0)
        valeur *= (2 + cran) / 2 if cran >= 0 else 2 / (2 - cran)
    if nom == "spe" and mon.status == Status.PAR:
        valeur /= 2
    return valeur


IMMUNITES = {
    "levitate": "GROUND", "eartheater": "GROUND", "flashfire": "FIRE",
    "wellbakedbody": "FIRE", "waterabsorb": "WATER", "stormdrain": "WATER",
    "dryskin": "WATER", "voltabsorb": "ELECTRIC", "lightningrod": "ELECTRIC",
    "motordrive": "ELECTRIC", "sapsipper": "GRASS",
}


def degats(attaquant, cible, attaque, tera=False):
    """Part des PV max de la cible retiree en moyenne (0 a 1 et plus)."""
    if attaque.category == MoveCategory.STATUS:
        return 0.0
    type_attaque = attaque.type
    if tera and attaque.id == "terablast":
        type_attaque = attaquant.tera_type
    if IMMUNITES.get(cible.ability) == type_attaque.name:
        return 0.0
    efficacite = cible.damage_multiplier(type_attaque)
    if efficacite == 0:
        return 0.0
    if attaque.damage:  # degats fixes : Ombre Nocturne, Frappe Atlas...
        fixe = attaquant.level if attaque.damage == "level" else attaque.damage
        return fixe / stat(cible, "hp")
    if attaque.id in ("superfang", "naturesmadness", "ruination"):
        return cible.current_hp_fraction / 2

    physique = attaque.category == MoveCategory.PHYSICAL
    att = stat(attaquant, "atk" if physique else "spa")
    if attaque.id == "bodypress":
        att = stat(attaquant, "def")
    elif attaque.id == "foulplay":
        att = stat(cible, "atk")
    contre_def = attaque.defensive_category == MoveCategory.PHYSICAL
    deff = stat(cible, "def" if contre_def else "spd")

    puissance = attaque.base_power * attaque.expected_hits
    if attaque.id == "knockoff" and cible.item:
        puissance *= 1.5
    if attaque.id == "facade" and attaquant.status:
        puissance *= 2
    d = ((2 * attaquant.level / 5 + 2) * puissance * att / deff) / 50 + 2

    originaux = [t for t in attaquant.types if t]
    stab = 1.5 if type_attaque in originaux else 1.0
    if tera and type_attaque == attaquant.tera_type:
        stab = 2.0 if type_attaque in originaux else 1.5
    d *= stab * efficacite * 0.925 * min(1, attaque.accuracy)
    if physique and attaquant.status == Status.BRN and attaquant.ability != "guts":
        d /= 2
    if attaquant.item == "lifeorb":
        d *= 1.3
    elif attaquant.item == ("choiceband" if physique else "choicespecs"):
        d *= 1.5
    if cible.item == "assaultvest" and not contre_def:
        d /= 1.5
    return d / stat(cible, "hp")


def meilleure_attaque(attaquant, cible, attaques):
    return max((degats(attaquant, cible, a) for a in attaques), default=0.0)


# --- le tableau du tour -----------------------------------------------------

@dataclass
class Coup:
    """Un coup possible : une attaque, ou un changement de Pokemon."""
    nom: str
    attaque: Move | None = None
    entrant: Pokemon | None = None
    tera: bool = False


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


def resoudre(tableau):
    """Le coeur du bot : OpenSpiel resout le jeu a somme nulle du tour."""
    gains = np.asarray(tableau, dtype=float)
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


class Estimateur:
    """Estime le resultat d'un tour : positif = bon pour moi, negatif = mauvais."""

    def __init__(self, combat):
        self.combat = combat
        self.moi = combat.active_pokemon
        self.lui = combat.opponent_active_pokemon
        self.memoire = {}
        self.face_a_face = {}

    def _degats(self, a, c, coup):
        cle = (id(a), id(c), coup.attaque.id, coup.tera)
        if cle not in self.memoire:
            self.memoire[cle] = degats(a, c, coup.attaque, coup.tera)
        return self.memoire[cle]

    def _position(self, moi, lui):
        """Qui menace le plus l'autre, une fois le tour termine ?"""
        cle = (id(moi), id(lui))
        if cle not in self.face_a_face:
            a = meilleure_attaque(moi, lui, moi.moves.values())
            b = meilleure_attaque(lui, moi, attaques_possibles(lui))
            avantage = 0.1 if stat(moi, "spe") > stat(lui, "spe") else -0.1
            self.face_a_face[cle] = min(a, 1) - min(b, 1) + avantage
        return self.face_a_face[cle]

    def _effet(self, coup, moi, lui, pv, camp_adverse, reste):
        """Valeur approximative d'une attaque qui ne fait pas de degats."""
        a = coup.attaque
        if a.id in PIEGES:
            return 0 if PIEGES[a.id] in camp_adverse else 0.08 * max(reste - 1, 0)
        if a.heal and a.category == MoveCategory.STATUS:
            return min(a.heal, 1 - pv) * 0.9
        if a.status and a.category == MoveCategory.STATUS:
            if lui.status or (a.status == Status.PAR and lui.damage_multiplier(a) == 0):
                return 0
            return 0.3 * min(1, a.accuracy)
        gains = a.self_boost or (a.boosts if a.target.name == "SELF" else None)
        if gains and a.category == MoveCategory.STATUS:
            utile = sum(min(v, 6 - moi.boosts.get(s, 0)) for s, v in gains.items())
            return 0.12 * max(utile, 0) * pv
        return 0

    def gain(self, mien, sien):
        c = self.combat
        moi, lui = mien.entrant or self.moi, sien.entrant or self.lui
        pv_moi, pv_lui = moi.current_hp_fraction, lui.current_hp_fraction
        depart_moi, depart_lui = pv_moi, pv_lui
        if mien.entrant:
            pv_moi -= self._pieges_subis(moi, c.side_conditions)
        if sien.entrant:
            pv_lui -= self._pieges_subis(lui, c.opponent_side_conditions)

        prio = lambda k: k.attaque.priority if k.attaque else 99
        if prio(mien) != prio(sien):
            premier = prio(mien) > prio(sien)
        else:
            premier = stat(moi, "spe") > stat(lui, "spe")

        effets = 0.0
        ordre = [("moi", mien), ("lui", sien)]
        for qui, coup in ordre if premier else reversed(ordre):
            if not coup.attaque:
                continue
            if qui == "moi" and pv_moi > 0:
                pv_lui -= self._degats(moi, lui, coup)
                reste = 6 - sum(m.fainted for m in c.opponent_team.values())
                effets += self._effet(coup, moi, lui, pv_moi,
                                      c.opponent_side_conditions, reste)
            elif qui == "lui" and pv_lui > 0:
                pv_moi -= self._degats(lui, moi, coup)
                reste = sum(not m.fainted for m in c.team.values())
                effets -= self._effet(coup, lui, moi, pv_lui, c.side_conditions, reste)

        pv_moi, pv_lui = max(pv_moi, 0), max(pv_lui, 0)
        total = (depart_lui - pv_lui) - (depart_moi - pv_moi) + effets
        if pv_lui == 0:
            total += BONUS_KO
        if pv_moi == 0:
            total -= BONUS_KO
        if pv_moi > 0 and pv_lui > 0:
            total += POIDS_POSITION * self._position(moi, lui)
        if mien.tera:
            total -= 0.05  # la Teracristallisation ne sert qu'une fois
        return total

    @staticmethod
    def _pieges_subis(mon, camp):
        if mon.item == "heavydutyboots":
            return 0
        perte = 0
        if SideCondition.STEALTH_ROCK in camp:
            perte += 0.125 * mon.damage_multiplier(PokemonType.ROCK)
        if SideCondition.SPIKES in camp and mon.damage_multiplier(
                Move("earthquake", gen=9)) > 0:
            perte += [0, 1 / 8, 1 / 6, 1 / 4][min(camp[SideCondition.SPIKES], 3)]
        return perte


class BotOpenSpiel(Player):
    """Joue la strategie d'equilibre du tableau, calculee par OpenSpiel."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.reflexions = {}   # combat -> liste de Reflexion
        self.erreurs = 0

    def mes_coups(self, combat):
        coups = [Coup(nom_attaque(a), attaque=a) for a in combat.available_moves]
        if combat.can_tera and combat.active_pokemon.tera_type:
            coups += [Coup(nom_attaque(a) + " + Téra", attaque=a, tera=True)
                      for a in combat.available_moves
                      if a.category != MoveCategory.STATUS]
        coups += [Coup("→ " + nom_pokemon(m), entrant=m)
                  for m in combat.available_switches]
        return coups

    def coups_adverses(self, combat):
        lui = combat.opponent_active_pokemon
        toutes = attaques_possibles(lui)
        # les attaques vues, plus les 4 plus dangereuses parmi les possibles
        inconnues = sorted((a for a in toutes if a.id not in lui.moves),
                           key=lambda a: -degats(lui, combat.active_pokemon, a))
        gardees = list(lui.moves.values()) + inconnues[:4]
        coups = [Coup(nom_attaque(a) + ("" if a.id in lui.moves else " ?"), attaque=a)
                 for a in gardees]
        coups += [Coup("→ " + nom_pokemon(m), entrant=m)
                  for m in combat.opponent_team.values()
                  if m is not lui and not m.fainted]
        return coups

    def choose_move(self, combat):
        try:
            return self.reflechir(combat)
        except Exception:
            # Un cas imprevu ne doit pas bloquer le combat : on le signale et on joue.
            self.erreurs += 1
            self.logger.exception("Tour %s : coup au hasard", combat.turn)
            return self.choose_random_move(combat)

    def reflechir(self, combat):
        moi, lui = combat.active_pokemon, combat.opponent_active_pokemon
        if not moi or not lui or lui.fainted and not combat.available_switches:
            return self.choose_random_move(combat)

        if any("priority" not in a.entry for a in combat.available_moves):
            return self.choose_random_move(combat)   # tour de recharge : aucun choix

        if combat.force_switch or not combat.available_moves:
            # Pas de choix simultane ici : on envoie le meilleur face-a-face.
            if not combat.available_switches:
                return self.choose_random_move(combat)
            est = Estimateur(combat)
            return self.create_order(max(
                combat.available_switches,
                key=lambda m: est._position(m, lui) + 0.3 * m.current_hp_fraction))

        miens, siens = self.mes_coups(combat), self.coups_adverses(combat)
        if not siens:
            return self.choose_random_move(combat)
        est = Estimateur(combat)
        tableau = [[est.gain(m, s) for s in siens] for m in miens]
        p, q, valeur = resoudre(tableau)
        i = self.tirer(p, tableau)
        self.reflexions.setdefault(combat.battle_tag, []).append(Reflexion(
            combat.turn, [m.nom for m in miens], [s.nom for s in siens],
            [[round(x, 3) for x in l] for l in tableau],
            [round(float(x), 3) for x in p], [round(float(x), 3) for x in q],
            round(valeur, 3), i, nom_pokemon(moi), nom_pokemon(lui)))
        return self.create_order(miens[i].attaque or miens[i].entrant,
                                 terastallize=miens[i].tera)

    def tirer(self, probas, tableau):
        return random.choices(range(len(probas)), weights=probas)[0]


class BotPrudent(BotOpenSpiel):
    """Meme tableau, sans hasard : le coup dont le pire resultat est le moins mauvais."""

    def tirer(self, probas, tableau):
        return int(np.argmax([min(ligne) for ligne in tableau]))
