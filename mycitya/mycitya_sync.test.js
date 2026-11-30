// Tests de mycitya_sync.js contre un extranet simulé : node --test mycitya/
'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const lib = require('./mycitya_sync.js');

const sansAttente = async () => {};

/** Un document simulé. */
const doc = (dossier, i, extra = {}) => ({
  guid: 'g-' + dossier + '-' + i, nom: 'DOC_' + dossier + '_' + i, nomGed: 'DOC_' + dossier + '_' + i,
  dateUpload: '2026-01-' + String((i % 28) + 1).padStart(2, '0') + ' 10:00:00', extension: '.pdf',
  size: 1000 + i, emplacement: 'STOCK/' + dossier + '/' + i, arborescence: dossier,
  droits: 'NON_VISIBLE', dateCreated: '2026-01-01 10:00:00', source: 'SPOOL', ...extra,
});

/**
 * Extranet simulé : arbre { id: { nom, pere, docs, sous: [ids] } }. Options : taille de page
 * plafonnée par le serveur, paramètre page ignoré, documentsCount plafonné, dossiers en panne.
 */
function extranet(arbre, {
  plafondPage = Infinity, ignorePage = false, plafondCompte = Infinity, enPanne = new Set(),
  depuisZero = false, pagesEnPanne = new Set(), tailleMaxSansPanne = Infinity,
} = {}) {
  const appels = [];
  const lire = async (id, page, tailleDemandee = lib.TAILLE_PAGE) => {
    appels.push([id, page, tailleDemandee]);
    const d = arbre[id];
    if (!d || enPanne.has(id)) throw new Error('HTTP 500');
    if (pagesEnPanne.has(id + ':' + page) || tailleDemandee > tailleMaxSansPanne) throw new Error('réponse sans payload');
    const taille = Math.min(tailleDemandee, plafondPage);
    // depuisZero : la page 0 est la première, la page 1 la deuxième
    const p = ignorePage ? 1 : depuisZero ? Math.max(page, 0) + 1 : page;
    return {
      directory: {
        idArbo: id, nom: d.nom, nomGed: d.nom, pere: d.pere, type: 'DOSSIER',
        documentsCount: Math.min(d.docs.length, plafondCompte), foldersCount: d.sous.length,
      },
      docs: d.docs.slice((p - 1) * taille, p * taille),
      // forme supposée des sous-dossiers (non observée) : une liste d'objets dossier
      folders: d.sous.map(s => ({ idArbo: s, nom: arbre[s].nom, pere: id, type: 'DOSSIER' })),
    };
  };
  return { lire, appels };
}

const range = n => [...Array(n).keys()];

function arbreType() {
  return {
    HAUT: { nom: 'Syndic', pere: null, docs: [], sous: ['R'] },
    R: { nom: 'Immeuble', pere: 'HAUT', docs: [doc('R', 0)], sous: ['F', 'A'] },
    F: { nom: 'Factures', pere: 'R', docs: [], sous: ['F25'] },
    F25: { nom: '20250101', pere: 'F', docs: range(123).map(i => doc('F25', i)), sous: [] },
    A: { nom: 'Ag cs', pere: 'R', docs: range(3).map(i => doc('A', i)), sous: [] },
  };
}

test('un dossier de 123 documents est lu en entier, page après page', async () => {
  const { lire } = extranet(arbreType());
  const r = await lib.lireDossier(lire, 'F25');
  assert.equal(r.docs.size, 123);
  assert.equal(r.pages, 4); // 50 + 50 + 23 + une page vide
});

test('le serveur plafonne la taille des pages : on continue quand même', async () => {
  const { lire } = extranet(arbreType(), { plafondPage: 20 });
  const r = await lib.lireDossier(lire, 'F25');
  assert.equal(r.docs.size, 123);
});

test('documentsCount plafonné à 50 : on ne s\'arrête pas à 50', async () => {
  const { lire } = extranet(arbreType(), { plafondCompte: 50 });
  const r = await lib.lireDossier(lire, 'F25');
  assert.equal(r.docs.size, 123);
});

test('paramètre page ignoré : la page de doublons arrête la lecture, la grande page complète', async () => {
  const { lire, appels } = extranet(arbreType(), { ignorePage: true });
  const r = await lib.lireDossier(lire, 'F25');
  assert.equal(r.docs.size, 123);
  assert.deepEqual(r.essais, ['grande page : +73']);
  assert.deepEqual(appels.map(a => a[2]), [50, 50, 1000, 1000]);
});

test('paramètre page ignoré et pages plafonnées à 50 : le manque est signalé', async () => {
  const { lire } = extranet(arbreType(), { ignorePage: true, plafondPage: 50 });
  const r = await lib.parcourir(lire, { id: 'F', directory: { nom: 'Factures' } });
  assert.equal(r.docs.size, 50);
  assert.deepEqual(r.anomalies, ['Factures/20250101 : 123 document(s) annoncé(s), 50 trouvé(s)']);
});

test('pages numérotées à partir de 0 : la lecture depuis 0 complète', async () => {
  const { lire } = extranet(arbreType(), { depuisZero: true, plafondPage: 50 });
  const r = await lib.lireDossier(lire, 'F25');
  assert.equal(r.docs.size, 123);
  assert.ok(r.essais.some(e => e.startsWith('pages depuis 0')));
});

test('page 2 illisible : dossier partiel, documents gardés, rien de disparu', async () => {
  const arbre = arbreType();
  const p1 = await passage(arbre, null);
  const p2 = await passage(arbre, p1.inv, { pagesEnPanne: new Set(['F25:2']) });
  assert.equal(p2.enLigne.echecs.length, 1);
  assert.match(p2.enLigne.echecs[0].erreur, /lecture partielle, page 2/);
  assert.ok(p2.enLigne.docs.has('STOCK/F25/0'));
  assert.deepEqual(p2.changements.disparus, []);
});

test('page de 50 refusée par le serveur : on relit par pages de 10', async () => {
  const { lire } = extranet(arbreType(), { tailleMaxSansPanne: 10 });
  const r = await lib.lireDossier(lire, 'F25');
  assert.equal(r.docs.size, 123);
  assert.ok(r.essais.includes('pages de 10'));
});

test('les sous-dossiers sont trouvés, sans le dossier lui-même ni son père', () => {
  const p = {
    directory: { idArbo: 'F', pere: 'R', nom: 'Factures' },
    docs: [doc('F', 0)],
    parent: { idArbo: 'R', nom: 'Immeuble' },
    folders: [{ idArbo: 'F25', nom: '20250101', pere: 'F' }, { idArbo: 'F', nom: 'Factures' }],
  };
  assert.deepEqual([...lib.sousDossiers(p, 'F').keys()], ['F25']);
});

test('la racine est trouvée en remontant les pères, jusqu\'au plus haut lisible', async () => {
  const arbre = arbreType();
  const { lire } = extranet(arbre, { enPanne: new Set(['HAUT']) });
  const r = await lib.trouverRacine(lire, 'F25');
  assert.equal(r.id, 'R');
  assert.equal(r.directory.nom, 'Immeuble');
});

test('parcours complet : chemins, anomalies et dossiers en échec', async () => {
  const { lire } = extranet(arbreType(), { plafondCompte: 50 });
  const racine = await lib.trouverRacine(extranet(arbreType(), { enPanne: new Set(['HAUT']) }).lire, 'A');
  const r = await lib.parcourir(lire, racine);
  assert.equal(r.docs.size, 1 + 123 + 3);
  assert.equal(r.docs.get('STOCK/F25/7').chemin, 'Immeuble/Factures/20250101');
  assert.deepEqual(r.anomalies, ['Immeuble/Factures/20250101 : 50 document(s) annoncé(s), 123 trouvé(s)']);
  const enPanne = await lib.parcourir(extranet(arbreType(), { enPanne: new Set(['F']) }).lire, racine);
  assert.equal(enPanne.echecs.length, 1);
  assert.equal(enPanne.echecs[0].chemin, 'Immeuble/Factures');
});

/** Simule un passage : parcours, comparaison, tout téléchargé sauf les clés de echouent. */
async function passage(arbre, precedent, { echouent = new Set(), enPanne = new Set(), pagesEnPanne = new Set() } = {}, quand = '2026-12-01T10:00:00.000Z') {
  const lire = extranet(arbre, { enPanne, pagesEnPanne }).lire;
  const racine = await lib.trouverRacine(extranet(arbre, { enPanne: new Set(['HAUT']) }).lire, 'R');
  const enLigne = await lib.parcourir(lire, racine);
  const c = lib.comparer(precedent, enLigne, quand);
  for (const { cle } of c.aTelecharger) {
    if (echouent.has(cle)) continue;
    const e = c.entrees.get(cle);
    e.fichier = lib.attribuerFichier(e, c.entrees, cle);
    e.telechargeLe = quand;
    e.zip = 'z.zip';
  }
  const inv = lib.construireInventaire({ entrees: c.entrees, racine, dossiers: enLigne.dossiers, maintenant: quand, precedent });
  return { ...c, inv: lib.lireInventaire(JSON.stringify(inv)), enLigne };
}

test('incrémental : rien de nouveau, rien à télécharger', async () => {
  const arbre = arbreType();
  const p1 = await passage(arbre, null);
  assert.equal(p1.aTelecharger.length, 127);
  const p2 = await passage(arbre, p1.inv);
  assert.equal(p2.aTelecharger.length, 0);
  assert.equal(p2.inv.documents.length, 127);
});

test('incrémental : nouveau, modifié, déplacé, disparu', async () => {
  const arbre = arbreType();
  const p1 = await passage(arbre, null);
  arbre.A.docs.push(doc('A', 99));                                   // nouveau
  arbre.F25.docs[5] = { ...arbre.F25.docs[5], size: 99999 };         // modifié
  arbre.A.docs.push(arbre.F25.docs.pop());                           // déplacé
  arbre.A.docs.shift();                                              // disparu
  const p2 = await passage(arbre, p1.inv);
  assert.deepEqual(p2.changements.nouveaux, ['STOCK/A/99']);
  assert.deepEqual(p2.changements.modifies, ['STOCK/F25/5']);
  assert.deepEqual(p2.changements.deplaces, [{ cle: 'STOCK/F25/122', avant: 'Immeuble/Factures/20250101' }]);
  assert.deepEqual(p2.changements.disparus, ['STOCK/A/0']);
  assert.deepEqual(p2.aTelecharger.map(x => x.cle).sort(), ['STOCK/A/99', 'STOCK/F25/5']);
  const disparu = p2.inv.documents.find(d => d.emplacement === 'STOCK/A/0');
  assert.equal(disparu.disparuLe, '2026-12-01T10:00:00.000Z');
});

test('un échec de téléchargement est repris au passage suivant, y compris pour un document modifié', async () => {
  const arbre = arbreType();
  const p1 = await passage(arbre, null, { echouent: new Set(['STOCK/A/1']) });
  const p2 = await passage(arbre, p1.inv);
  assert.deepEqual(p2.changements.repris, ['STOCK/A/1']);
  arbre.A.docs[2] = { ...arbre.A.docs[2], size: 5 };
  const p3 = await passage(arbre, p2.inv, { echouent: new Set(['STOCK/A/2']) });
  assert.deepEqual(p3.changements.modifies, ['STOCK/A/2']);
  const p4 = await passage(arbre, p3.inv);
  assert.deepEqual(p4.changements.repris, ['STOCK/A/2']);
});

test('un dossier illisible ne fait pas disparaître ses documents', async () => {
  const arbre = arbreType();
  const p1 = await passage(arbre, null);
  const p2 = await passage(arbre, p1.inv, { enPanne: new Set(['F']) });
  assert.deepEqual(p2.changements.disparus, []);
  assert.equal(p2.inv.documents.length, 127);
});

test('deux documents du même nom dans un dossier ont deux fichiers distincts', async () => {
  const arbre = arbreType();
  arbre.A.docs.push(doc('A', 50, { nom: 'DOC_A_1', dateUpload: '2023-11-18 06:13:13' }));
  const p1 = await passage(arbre, null);
  const fichiers = p1.inv.documents.filter(d => d.nom === 'DOC_A_1').map(d => d.fichier).sort();
  assert.deepEqual(fichiers, ['Immeuble/Ag cs/DOC_A_1 (2023-11-18).pdf', 'Immeuble/Ag cs/DOC_A_1.pdf']);
});

test('téléchargement : nouvelles tentatives, puis échec avec la dernière erreur', async () => {
  const blob = new Blob(['%PDF-1.4 contenu']);
  let n = 0;
  const instable = async () => {
    n++;
    if (n < 3) throw new TypeError('Content-Length header of network response exceeds response Body.');
    return { ok: true, headers: new Headers({ 'content-type': 'application/pdf' }), blob: async () => blob };
  };
  const d = doc('A', 1, { size: blob.size });
  const r = await lib.telecharger(instable, d, { attendre: sansAttente });
  assert.equal(n, 3);
  assert.equal(r.alerte, null);
  const enPanne = async () => { throw new TypeError('coupé'); };
  await assert.rejects(lib.telecharger(enPanne, d, { attendre: sansAttente }), /coupé/);
  const html = async () => ({ ok: true, headers: new Headers({ 'content-type': 'text/html' }), blob: async () => new Blob(['<html>']) });
  await assert.rejects(lib.telecharger(html, d, { attendre: sansAttente, tentatives: 1 }), /session expirée/);
});

test('lots de zips : on ferme le lot avant qu\'il dépasse la taille maximale', () => {
  assert.equal(lib.lotPlein({ taille: 0 }, 500, 100), false);
  assert.equal(lib.lotPlein({ taille: 60 }, 40, 100), false);
  assert.equal(lib.lotPlein({ taille: 60 }, 41, 100), true);
});

test('lecteur de liste : URL, droits et nouvelles tentatives', async () => {
  const urls = [];
  let n = 0;
  const f = async url => {
    urls.push(url);
    if (++n === 1) return { ok: false, status: 502 };
    return { ok: true, json: async () => ({ payload: { docs: [] } }) };
  };
  const lire = lib.lecteurListe(f, 'Conseil syndical', { attendre: sansAttente });
  assert.equal(new URL(lib.urlListe('x', 1, 'd', 1000), 'https://e.invalid').searchParams.get('resultNumber'), '1000');
  assert.deepEqual(await lire('a+b==', 2), { docs: [] });
  const u = new URL(urls[1], 'https://exemple.invalid');
  assert.equal(u.searchParams.get('id'), 'a+b==');
  assert.equal(u.searchParams.get('droits'), 'Conseil syndical');
  assert.equal(u.searchParams.get('page'), '2');
});

test('le rapport liste chaque rubrique', async () => {
  const arbre = arbreType();
  const p1 = await passage(arbre, null);
  arbre.A.docs.push(doc('A', 99));
  const p2 = await passage(arbre, p1.inv);
  const t = lib.rapport({
    maintenant: '2026-12-01T10:00:00.000Z', precedent: p1.inv, enLigne: p2.enLigne, entrees: p2.entrees,
    changements: p2.changements, echecs: [{ cle: 'STOCK/A/99', erreur: 'coupé' }], alertes: [], nonFaits: [], zips: ['z.zip'],
  });
  assert.match(t, /Mode incrémental/);
  assert.match(t, /Nouveaux documents : 1\n {2}- Immeuble\/Ag cs\/DOC_A_99\.pdf/);
  assert.match(t, /Échecs de téléchargement \(retentés au prochain passage\) : 1\n.*: coupé/);
});

test('un fichier qui n\'est pas un inventaire est refusé', () => {
  assert.throws(() => lib.lireInventaire('{"a":1}'), /pas un inventaire/);
});
