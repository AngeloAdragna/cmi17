/* Joue des tours fictifs avec le vrai moteur de Pokemon Showdown.
 *
 * bot.py envoie une position (une ligne JSON), ce programme repond par le
 * tableau du tour : une ligne par coup du bot, une colonne par coup adverse.
 *
 * L'adversaire n'est connu qu'en partie. On tire donc plusieurs "mondes" :
 * le generateur PUBLIC du format propose des sets, et on ne garde que ceux qui
 * sont compatibles avec ce qui a ete vu (attaques, objet, talent).
 * Talents, objets, meteo, statuts, priorites, Mega... : c'est le moteur qui
 * applique les regles, rien n'est recode ici.
 */
'use strict';
const path = require('path');
const SIM = path.join(__dirname, 'serveur/dist/sim');
const {Battle} = require(path.join(SIM, 'battle.js'));
const {Teams} = require(path.join(SIM, 'teams.js'));
const {Dex, toID} = require(path.join(SIM, 'dex.js'));

const FORMAT = process.argv[2] || 'gen9championsrandombattle@@@Adjust Level = 50';
const dex = Dex.forFormat(Dex.formats.get(FORMAT));
const generateur = Teams.getGenerator(FORMAT);

// --- ce que vaut une position (reglages du bot) ------------------------------
const POIDS_POSITION = 0.35;   // importance du face-a-face apres le tour
const BONUS_KO = 0.25;         // mettre K.O. vaut plus que les PV retires
const MALUS_STATUT = {par: 0.12, brn: 0.12, psn: 0.08, tox: 0.15, slp: 0.25, frz: 0.25};
const PIEGES = {stealthrock: 0.06, spikes: 0.04, toxicspikes: 0.03, stickyweb: 0.04};
const ECRANS = {reflect: 0.08, lightscreen: 0.08, auroraveil: 0.14, tailwind: 0.08};
const VOLATILS = {substitute: 0.15, leechseed: -0.1, confusion: -0.08, saltcure: -0.12,
  curse: -0.2, yawn: -0.15, partiallytrapped: -0.06, aquaring: 0.05, focusenergy: 0.05};

// --- les sets possibles d'un Pokemon ------------------------------------------
const TIRAGES = 200;
const reserve = new Map();

function setsPossibles(espece, sansMega) {
  const cle = espece + sansMega;
  if (reserve.has(cle)) return reserve.get(cle);
  const vu = dex.species.get(espece);
  const famille = Object.keys(generateur.randomSets)
    .filter(k => dex.species.get(k).baseSpecies === vu.baseSpecies);
  // Une Mega entre en jeu sous sa forme de base : les deux restent possibles.
  const visible = k => { const s = dex.species.get(k); return s.battleOnly || s.name; };
  let cles = vu.isMega ? famille.filter(k => k === vu.id)
    : famille.filter(k => visible(k) === vu.name && !(sansMega && dex.species.get(k).isMega));
  if (!cles.length) cles = famille;
  const sets = [];
  for (let i = 0; cles.length && i < TIRAGES; i++) {
    sets.push(generateur.randomSet(cles[i % cles.length], {}, false, false));
  }
  reserve.set(cle, sets);
  return sets;
}

const verrouille = (set, derniere) => derniere && toID(set.item).startsWith('choice');
const peutJouer = (set, id, derniere) =>
  set.moves.includes(id) && !(verrouille(set, derniere) && derniere !== id);

/** Les sets compatibles avec ce qui a ete vu ; on assouplit s'il n'en reste aucun. */
function compatibles(m, sansMega) {
  const tous = setsPossibles(m.espece, sansMega);
  const vues = m.attaques.filter(a => dex.moves.get(a).exists && a !== 'struggle');
  const tests = [
    s => vues.every(a => s.moves.includes(a)),
    s => !m.objet || toID(s.item) === m.objet,
    s => !m.talent || dex.species.get(m.espece).isMega || toID(s.ability) === m.talent,
  ];
  for (let n = tests.length; n > 0; n--) {
    const ok = tous.filter(s => tests.slice(0, n).every(t => t(s)));
    if (ok.length) return ok;
  }
  const s = tous[0] || {species: m.espece, level: m.niveau, ability: '', item: '', moves: [],
    evs: {hp: 11, atk: 11, def: 11, spa: 11, spd: 11, spe: 11},
    ivs: {hp: 31, atk: 31, def: 31, spa: 31, spd: 31, spe: 31}};
  return [{...s, moves: [...new Set([...vues, ...s.moves])].slice(0, 4)}];
}

// --- recreer la position dans le moteur ----------------------------------------
function trouverEvs(m, moteur) {
  const espece = dex.species.get(m.espece);
  const evs = {}, ivs = {hp: 31, atk: 31, def: 31, spa: 31, spd: 31, spe: 31};
  for (const stat of ['hp', 'atk', 'def', 'spa', 'spd', 'spe']) {
    evs[stat] = 11;
    for (let ev = 11; ev >= 0; ev--) {
      const valeur = moteur.statModify(espece.baseStats,
        {evs: {[stat]: ev}, ivs, level: m.niveau, nature: 'Serious'}, stat);
      if (valeur === m.stats[stat]) { evs[stat] = ev; break; }
    }
  }
  return evs;
}

function poserEtat(b, p, m, set) {
  const espece = dex.species.get(m.espece);
  if (m.pv <= 0) {
    p.hp = 0; p.fainted = true; p.status = '';
    p.side.pokemonLeft--; p.side.totalFainted++;
    return;
  }
  const adverse = p.side.foe.active[0];
  if (m.statut) {
    p.setStatus(m.statut, adverse, null, true);
    if (m.statut === 'tox') p.statusState.stage = Math.min(m.compteur || 0, 15);
    if (m.statut === 'slp' || m.statut === 'frz') {
      p.statusState.time = Math.max(1, (p.statusState.time || 3) - (m.compteur || 0));
    }
  }
  if (m.actif) {
    if (m.derniere) { p.lastMove = dex.getActiveMove(m.derniere); p.lastMoveUsed = p.lastMove; }
    for (const v of m.volatils || []) {
      const perish = /^perish(\d)$/.exec(v);
      if (perish) {
        p.addVolatile('perishsong', adverse);
        if (p.volatiles.perishsong) p.volatiles.perishsong.duration = +perish[1];
      } else if (v in VOLATILS || ['taunt', 'encore', 'flashfire', 'disable', 'throatchop', 'healblock'].includes(v)) {
        try { p.addVolatile(v, adverse, v === 'partiallytrapped' ? dex.getActiveMove('whirlpool') : null); } catch {}
      }
    }
    if (m.protections) {
      p.addVolatile('stall');
      if (p.volatiles.stall) p.volatiles.stall.counter = 3 ** Math.min(m.protections, 6);
    }
    p.boosts = {...p.boosts, ...m.boosts};
    p.activeTurns = m.premierTour ? 1 : 2;
    p.activeMoveActions = m.premierTour ? 0 : 1;
    p.newlySwitched = false;
  }
  if (!espece.isMega && espece.id !== p.species.id && espece.battleOnly) p.setSpecies(espece, null);
  p.hp = Math.min(p.maxhp, Math.max(1, Math.round(m.pv * p.maxhp)));
  // Talent et objet en dernier : sinon ils se declencheraient une seconde fois.
  p.ability = p.baseAbility = toID(set.ability);
  p.abilityState = b.initEffectState({id: p.ability, target: p});
  p.item = m.objet === '' ? '' : toID(set.item);
  p.itemState = b.initEffectState({id: p.item, target: p});
  if (verrouille({item: p.item}, m.derniere)) {
    b.activeMove = dex.getActiveMove(m.derniere);
    p.addVolatile('choicelock');
    b.activeMove = null;
  }
  p.canMegaEvo = m.megaFaite ? false : b.actions.canMegaEvo(p);
}

function creerMonde(pos, setsMoi, setsLui) {
  const neutre = s => ({...s, ability: 'No Ability', item: '', nature: 'Serious'});
  const b = new Battle({formatid: FORMAT, seed: [1, 2, 3, 4],
    p1: {name: 'moi', team: setsMoi.map(neutre)}, p2: {name: 'lui', team: setsLui.map(neutre)}});
  // `side.pokemon` garde l'ordre de l'equipe : le numero 0 est au combat.
  [[b.p1, pos.moi, setsMoi], [b.p2, pos.lui, setsLui]].forEach(([camp, mons, sets]) => {
    camp.pokemon.forEach((p, i) => {
      const m = mons[i] || {espece: p.species.name, pv: 1, attaques: []};
      poserEtat(b, p, {...m, megaFaite: camp === b.p1 ? pos.megaMoi : pos.megaLui}, sets[i]);
    });
  });
  for (const [camp, conditions] of [[b.p1, pos.campMoi], [b.p2, pos.campLui]]) {
    for (const [id, n] of Object.entries(conditions)) {
      const couches = id === 'spikes' || id === 'toxicspikes' ? n : 1;
      for (let i = 0; i < couches; i++) camp.addSideCondition(id, camp.foe.active[0]);
      if (camp.sideConditions[id]?.duration) camp.sideConditions[id].duration = Math.max(1, n);
    }
  }
  const lanceur = b.p1.active[0];
  if (pos.meteo) {
    b.field.setWeather(pos.meteo[0], lanceur);
    if (b.field.weatherState.duration) b.field.weatherState.duration = pos.meteo[1];
  }
  for (const [id, duree] of pos.champs) {
    const etat = id.endsWith('terrain')
      ? b.field.setTerrain(id, lanceur) && b.field.terrainState
      : b.field.addPseudoWeather(id, lanceur) && b.field.pseudoWeather[id];
    if (etat?.duration) etat.duration = duree;
  }
  b.turn = Math.max(1, pos.tour);
  for (const camp of b.sides) {
    const p = camp.active[0];
    p.trapped = p.maybeTrapped = false;
    if (p.hp) b.runEvent('TrapPokemon', p);
  }
  if (b.sides.every(c => c.active[0].hp)) b.makeRequest('move');   // sinon : remplacement
  b.log = [];
  return JSON.stringify(b.toJSON());
}

/** Rouvre un monde. Le hasard y est "moyen" : degats moyens, et chaque monde k
 *  represente une tranche egale des chances (precision, paralysie...). */
function ouvrir(monde, k, n) {
  const b = Battle.fromJSON(monde);
  const u = {p1: (k + 0.5) / n, p2: (((k * 2 + 1) % n) + 0.5) / n};
  b.randomChance = (num, den) => {
    const chance = num / den;
    if (chance < 0.1) return false;   // coups critiques ordinaires, gel...
    return u[b.activePokemon?.side.id || 'p1'] < chance;
  };
  b.randomizer = d => Math.trunc(d * 0.925);
  return b;
}

// --- evaluer --------------------------------------------------------------------
const ABSORBE = {voltabsorb: 'Electric', lightningrod: 'Electric', motordrive: 'Electric',
  waterabsorb: 'Water', stormdrain: 'Water', dryskin: 'Water', flashfire: 'Fire',
  wellbakedbody: 'Fire', sapsipper: 'Grass', eartheater: 'Ground'};
const PERCE = ['moldbreaker', 'teravolt', 'turboblaze'];

/** Degats moyens d'une attaque, en part des PV max, et son efficacite. */
function estimer(b, source, cible, id) {
  const rien = {d: 0, eff: 0};
  const m = dex.getActiveMove(id);
  if (m.category === 'Status') return rien;
  m.hit = 1;
  b.singleEvent('ModifyType', m, null, source, cible, m, m);
  b.runEvent('ModifyType', source, cible, m, m);
  const type = m.type;
  if (!PERCE.includes(source.ability)) {
    if (ABSORBE[cible.ability] === type || (cible.ability === 'soundproof' && m.flags.sound) ||
        (cible.ability === 'bulletproof' && m.flags.bullet)) return rien;
  }
  if ((id === 'fakeout' || id === 'firstimpression') && source.activeMoveActions > 1) return rien;
  let d;
  try { d = b.actions.getDamage(source, cible, m, true); } catch { d = 0; }
  if (!d) return rien;
  if (Array.isArray(m.multihit)) d *= source.ability === 'skilllink' ? m.multihit[1] : 3;
  else if (m.multihit) d *= m.multihit * (m.multiaccuracy ? 0.85 : 1);
  if (m.accuracy !== true) d *= Math.min(1, m.accuracy / 100);
  if (m.flags.charge && source.item !== 'powerherb' &&
      !(id.startsWith('solar') && b.field.isWeather('sunnyday'))) d /= 2;
  if (m.flags.recharge) d *= 0.6;
  if (id === 'focuspunch') d *= 0.3;
  return {d: d / cible.maxhp, eff: 2 ** dex.getEffectiveness(type, cible)};
}

const menace = (b, s, c) => s.moveSlots.reduce(
  (max, a) => a.disabled ? max : Math.max(max, estimer(b, s, c, a.id).d), 0);

/** Qui menace le plus l'autre ? Positif = bon pour le camp de `moi`. */
function position(b, moi, lui) {
  const a = Math.min(1, menace(b, moi, lui) / (lui.hp / lui.maxhp));
  const c = Math.min(1, menace(b, lui, moi) / (moi.hp / moi.maxhp));
  return a - c + (moi.getActionSpeed() > lui.getActionSpeed() ? 0.1 : -0.1);
}

function valeurCamp(camp) {
  let total = 0, vivants = 0;
  for (const p of camp.pokemon) {
    if (p.fainted || p.hp <= 0) continue;
    vivants++;
    total += BONUS_KO + p.hp / p.maxhp - (MALUS_STATUT[p.status] || 0);
  }
  for (const id in PIEGES) {
    const e = camp.sideConditions[id];
    if (e) total -= PIEGES[id] * (e.layers || 1) * Math.max(vivants - 1, 0);
  }
  for (const id in ECRANS) if (camp.sideConditions[id]) total += ECRANS[id];
  const p = camp.active[0];
  if (p && p.hp > 0) {
    for (const v in VOLATILS) if (p.volatiles[v]) total += VOLATILS[v];
    const crans = Object.values(p.boosts).reduce((s, x) => s + x, 0);
    total += 0.04 * Math.max(-4, Math.min(4, crans)) * p.hp / p.maxhp;
  }
  return total;
}

function valeur(b) {
  if (b.ended) return b.winner === 'moi' ? 3 : b.winner ? -3 : 0;
  const moi = b.p1.active[0], lui = b.p2.active[0];
  let total = valeurCamp(b.p1) - valeurCamp(b.p2);
  if (moi.hp > 0 && lui.hp > 0) total += POIDS_POSITION * position(b, moi, lui);
  return total;
}

/** Joue un tour complet et renvoie ce que vaut la position obtenue. */
function jouer(monde, k, n, mien, sien, connus) {
  const b = ouvrir(monde, k, n);
  if (!b.choose('p1', mien)) b.p1.autoChoose();
  if (!b.p2.isChoiceDone()) {
    const mega = b.p2.active[0].canMegaEvo && sien.startsWith('move') ? ' mega' : '';
    if (!b.choose('p2', sien + mega)) b.choose('p2', 'default');
  }
  // Demi-Tour, Change-Eclair... : le remplacant se choisit au milieu du tour.
  for (let i = 0; i < 4 && !b.ended && b.requestState === 'switch'; i++) {
    const camps = b.sides.filter(s => s.activeRequest?.forceSwitch);
    if (!camps.length || camps.some(s => s.active[0].hp <= 0)) break;
    for (const s of camps) {
      const face = s.foe.active[0];
      let mieux = -Infinity, choix = 0;
      s.pokemon.forEach((p, j) => {
        if (p.isActive || p.hp <= 0 || (s.id === 'p2' && j >= connus && choix)) return;
        const v = face.hp > 0 ? position(b, p, face) : p.hp / p.maxhp;
        if (v > mieux) { mieux = v; choix = j + 1; }
      });
      if (!b.choose(s.id, 'switch ' + choix)) b.choose(s.id, 'default');
    }
  }
  return valeur(b);
}

// --- repondre a une demande ----------------------------------------------------
const moyenne = l => l.reduce((s, x) => s + x, 0) / l.length;
const arrondi = x => Math.round(x * 1000) / 1000;

function repartition(sets, champ) {
  const n = {};
  for (const s of sets) n[s[champ]] = (n[s[champ]] || 0) + 1;
  const [nom, k] = Object.entries(n).sort((a, b) => b[1] - a[1])[0];
  return {nom, chance: arrondi(k / sets.length)};
}

function repondre(pos) {
  const N = pos.mondes;
  const moteur = repondre.moteur ||= new Battle({formatid: FORMAT});
  const setsMoi = pos.moi.map(m => ({species: m.espece, name: m.espece, level: m.niveau,
    gender: m.genre, moves: m.attaques, ability: m.talent, item: m.objet,
    evs: trouverEvs(m, moteur), ivs: {hp: 31, atk: 31, def: 31, spa: 31, spd: 31, spe: 31}}));

  // Chez l'adversaire : les Pokemon vus (sets tires au sort), puis des inconnus.
  // Une equipe n'a qu'une Mega : si on l'a vue, les autres n'en sont pas.
  const estPierre = objet => !!objet && !!dex.items.get(objet).megaStone;
  const possibles = pos.lui.map((m, i) => compatibles(m,
    pos.megaLui || pos.lui.some((x, j) => j !== i && estPierre(x.objet))));
  const habiller = (set, m) => {
    const espece = dex.species.get(m.espece);
    return espece.isMega ? {...set, species: espece.name, gender: m.genre, ability: espece.abilities[0]}
      : {...set, species: espece.battleOnly || espece.name, gender: m.genre};
  };
  const vus = new Set(pos.lui.map(m => dex.species.get(m.espece).baseSpecies));
  const mondes = {};
  const mondesAvec = id => {   // N mondes ou l'adversaire peut jouer l'attaque `id`
    if (mondes[id]) return mondes[id];
    const actif = id ? possibles[0].filter(s => peutJouer(s, id, pos.lui[0].derniere)) : possibles[0];
    return mondes[id] = Array.from({length: N}, (_, k) => {
      const choisir = l => l[Math.floor((k + Math.random()) * l.length / N)];
      const sets = possibles.map((l, i) => habiller(choisir(i ? l : actif), pos.lui[i]));
      const inconnus = generateur.getTeam().filter(s =>
        !vus.has(dex.species.get(s.species).baseSpecies) &&
        !(estPierre(s.item) && (pos.megaLui || sets.some(x => estPierre(x.item)))));
      while (sets.length < 6 && inconnus.length) sets.push(inconnus.pop());
      return creerMonde(pos, setsMoi, sets);
    });
  };
  const ouverts = mondesAvec('').map((m, k) => ouvrir(m, k, N));
  const [moi0, lui0] = [ouverts[0].p1.active[0], ouverts[0].p2.active[0]];

  if (pos.remplacer) {   // pas de choix simultane : on compare les entrants
    return {scores: pos.miens.map(c => moyenne(mondesAvec('').map((m, k) => {
      const b = ouvrir(m, k, N);
      b.actions.switchIn(b.p1.pokemon[c.place], 0, null, true);
      const p = b.p1.active[0], face = b.p2.active[0];
      if (p.hp <= 0) return -2;
      return (face.hp > 0 ? position(b, p, face) : 0) + 0.3 * p.hp / p.maxhp;
    })))};
  }

  // Les colonnes : attaques vues, attaques probables, remplacants deja vus.
  const lui = pos.lui[0], sets = possibles[0];
  const vues = lui.attaques.filter(a => sets.some(s => peutJouer(s, a, lui.derniere)));
  const chances = {};
  for (const s of sets) for (const a of s.moves) {
    if (peutJouer(s, a, lui.derniere)) chances[a] = (chances[a] || 0) + 1 / sets.length;
  }
  const danger = a => moyenne(ouverts.map(b => estimer(b, b.p2.active[0], b.p1.active[0], a).d));
  const interet = a => chances[a] * (0.25 + Math.min(1, danger(a)));
  const inconnues = Object.keys(chances).filter(a => !vues.includes(a) && chances[a] >= 0.08)
    .sort((a, b) => interet(b) - interet(a)).slice(0, Math.max(3, 7 - vues.length));
  const siens = [...vues, ...inconnues].map(a =>
    ({genre: 'attaque', id: a, vue: lui.attaques.includes(a), chance: arrondi(Math.min(1, chances[a] || 1))}));
  if (!ouverts.every(b => b.p2.active[0].trapped)) {
    pos.lui.forEach((m, i) => { if (i && m.pv > 0) siens.push({genre: 'changement', place: i, chance: 1}); });
  }
  if (!siens.length) siens.push({genre: 'attaque', id: 'struggle', vue: true, chance: 1});

  const ordre = c => c.genre === 'changement' ? `switch ${c.place + 1}` : `move ${c.id}${c.mega ? ' mega' : ''}`;
  const depart = valeurCamp(ouverts[0].p1) - valeurCamp(ouverts[0].p2);
  const colonnes = siens.map(s => mondesAvec(s.genre === 'attaque' && chances[s.id] ? s.id : ''));
  const tableau = pos.miens.map(m => siens.map((s, j) => moyenne(colonnes[j].map(
    (monde, k) => jouer(monde, k, N, ordre(m), ordre(s), pos.lui.length)))) );

  // Une attaque que l'adversaire n'a peut-etre pas : s'il ne l'a pas, il joue
  // l'attaque la plus credible a la place.
  const attaques = siens.map((s, j) => j).filter(j => siens[j].genre === 'attaque');
  const credible = attaques.reduce((x, j) =>
    x < 0 || interet(siens[j].id) > interet(siens[x].id) ? j : x, -1);
  if (credible >= 0 && chances[siens[credible].id]) {
    for (const ligne of tableau) for (const j of attaques) {
      const f = siens[j].chance;
      if (j !== credible && f < 1) ligne[j] = f * ligne[j] + (1 - f) * ligne[credible];
    }
  }

  // De quoi expliquer chaque coup dans la page web.
  const megas = ouverts.map((_, k) => {
    const b = ouvrir(mondesAvec('')[k], k, N);
    if (b.p1.active[0].canMegaEvo) b.actions.runMegaEvo(b.p1.active[0]);
    return b;
  });
  const decrire = (bs, source, cible, id) => {
    const l = bs.map(b => estimer(b, source(b), cible(b), id));
    return {degats: arrondi(moyenne(l.map(x => x.d))), efficacite: l[0].eff};
  };
  const actif1 = b => b.p1.active[0], actif2 = b => b.p2.active[0];
  const attaquesLui = siens.filter(s => s.genre === 'attaque').map(s => s.id);
  const attaquesMoi = pos.miens.filter(m => m.genre === 'attaque').map(m => m.id);
  const pire = (ids, source, cible) => ids.reduce((max, id) => {
    const d = decrire(ouverts, source, cible, id).degats;
    return d > max.subit ? {subit: d, par: id} : max;
  }, {subit: 0, par: ''});
  return {
    tableau: tableau.map(l => l.map(x => arrondi(x - depart))),
    siens: siens.map(s => s.genre === 'attaque'
      ? {...s, ...decrire(ouverts, actif2, actif1, s.id)}
      : {...s, ...pire(attaquesMoi, actif1, b => b.p2.pokemon[s.place])}),
    miens: pos.miens.map(m => m.genre === 'attaque'
      ? decrire(m.mega ? megas : ouverts, actif1, actif2, m.id)
      : pire(attaquesLui, actif2, b => b.p1.pokemon[m.place])),
    plusRapide: moi0.getActionSpeed() > lui0.getActionSpeed(),
    savoir: {
      objet: lui.objet === null ? {...repartition(sets, 'item'), vu: false} : {nom: lui.objet, vu: true},
      talent: lui.talent ? {nom: lui.talent, vu: true} : {...repartition(sets, 'ability'), vu: false},
      mega: pos.megaLui || dex.species.get(lui.espece).isMega ? null
        : arrondi(sets.filter(s => estPierre(s.item)).length / sets.length),
    },
  };
}

/** Fiches pour le mode "jouer" : uniquement ce qui est connu du joueur. */
function ficher(pos) {
  const moteur = repondre.moteur ||= new Battle({formatid: FORMAT});
  const types = m => dex.species.get(m.espece).types;
  const efficacite = (attaque, cible) => {
    if (!cible || attaque.category === 'Status') return null;
    return dex.getImmunity(attaque.type, types(cible))
      ? 2 ** dex.getEffectiveness(attaque.type, types(cible)) : 0;
  };
  const camp = (mons, cible, megaFaite) => mons.map(m => {
    const espece = dex.species.get(m.espece), pierre = m.objet && dex.items.get(m.objet).megaStone;
    const mega = !megaFaite && pierre && dex.species.get(pierre[espece.name] || pierre[espece.baseSpecies]);
    const vitesse = (m.stats && m.stats.spe) || moteur.statModify(espece.baseStats,
      {evs: {spe: 11}, ivs: {spe: 31}, level: m.niveau, nature: 'Serious'}, 'spe');
    return {
      espece: espece.id, types: types(m).map(toID), pv: arrondi(m.pv), stats: m.stats || null, vitesse,
      statut: m.statut, talent: m.talent || null, objet: m.objet, actif: m.actif, boosts: m.boosts || {},
      mega: mega && mega.exists ? {espece: mega.id, types: mega.types.map(toID),
        talent: toID(mega.abilities[0]), stats: mega.baseStats, avant: espece.baseStats} : null,
      attaques: m.attaques.map(id => dex.moves.get(id)).filter(a => a.exists).map(a => ({
        id: a.id, type: toID(a.type), categorie: a.category, puissance: a.basePower,
        precision: a.accuracy === true ? null : a.accuracy, priorite: a.priority,
        efficacite: efficacite(a, cible)})),
    };
  });
  const actif = mons => mons.find(m => m.actif && m.pv > 0);
  return {moi: camp(pos.moi, actif(pos.lui), pos.megaMoi), lui: camp(pos.lui, actif(pos.moi), pos.megaLui)};
}

if (require.main === module) {
  require('readline').createInterface({input: process.stdin}).on('line', ligne => {
    let reponse;
    try {
      const demande = JSON.parse(ligne);
      reponse = demande.fiches ? ficher(demande) : repondre(demande);
    } catch (e) { reponse = {erreur: e.stack}; }
    process.stdout.write(JSON.stringify(reponse) + '\n');
  });
}
module.exports = {repondre, creerMonde, ouvrir, jouer, FORMAT};
