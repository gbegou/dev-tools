// Synchronisation des documents de l'extranet MyCitya (my.citya.com).
//
// À coller dans la console du navigateur, sur une page de my.citya.com où l'on est connecté
// (mode d'emploi : README.md à côté de ce fichier).
//
// - Mode complet : sans inventaire précédent, tous les documents sont téléchargés.
// - Mode incrémental : avec l'inventaire du passage précédent (inventaire.json), seuls les
//   documents nouveaux, modifiés ou en échec la dernière fois sont téléchargés.
//
// Le script parcourt tout l'arbre des dossiers par le service web de l'extranet, page par page,
// et range les fichiers par dossier dans des zips d'au plus TAILLE_MAX_ZIP octets, téléchargés au
// fur et à mesure (un seul gros zip dépasse ce que Firefox sait construire en mémoire). Chaque zip
// contient l'inventaire à jour de ce qui est déjà téléchargé, et un dernier fichier
// inventaire.json est téléchargé à part à la fin, avec nouveautes.txt dans le dernier zip.
//
// Le script ne contient ni identifiant ni cookie : il utilise la session ouverte dans le
// navigateur, et trouve le dossier de départ dans les requêtes déjà faites par la page.
//
// Chargé par Node (tests), il exporte ses fonctions au lieu de s'exécuter.

(() => {
  'use strict';

  const API_LISTE = '/V5/webservice/gedservice/SearchArborescenceContentServlet';
  const API_FICHIER = '/V5/webservice/gedservice/getFileByFTPServlet';
  const JSZIP_URL = 'https://cdnjs.cloudflare.com/ajax/libs/jszip/3.10.1/jszip.min.js';
  const DROITS_PAR_DEFAUT = 'Conseil syndical';
  const TAILLE_PAGE = 50;
  const GRANDE_PAGE = 1000;
  const PETITE_PAGE = 10;
  const PAGES_MAX = 200;
  const REMONTEE_MAX = 15;
  const TENTATIVES = 4; // 1 essai + 3 nouvelles tentatives
  const ATTENTES_MS = [2000, 5000, 15000];
  const PAUSE_MS = 300;
  const TAILLE_MAX_ZIP = 150 * 1024 * 1024;
  const FORMAT = 'mycitya-inventaire';
  const VERSION = 1;
  const CLE_STOCKAGE = 'mycitya-sync';

  const dormir = ms => new Promise(r => setTimeout(r, ms));

  /** Nom utilisable comme nom de fichier ou de dossier dans un zip. */
  const nettoyer = n =>
    String(n ?? '').replace(/[\\/:*?"<>|\u0000-\u001f]/g, '_').replace(/\s+/g, ' ').trim() ||
    'sans_nom';

  /** Clé d'un document : son emplacement de stockage, sinon son guid. */
  const cleDoc = d => d.emplacement || (d.guid ? 'guid:' + d.guid : '');

  const urlListe = (id, page, droits, taille = TAILLE_PAGE) =>
    API_LISTE + '?' + new URLSearchParams({
      cabinet: 'true', droits, id, page: String(page), resultNumber: String(taille),
      sortName: 'DESCENDING_DATE', toJson: 'true',
    });

  const urlFichier = d =>
    API_FICHIER + '?emplacement=' + encodeURIComponent(d.emplacement) + '&cabinet=true&nomFile=' +
    encodeURIComponent(d.nom || d.nomGed) + '&extension=' + encodeURIComponent(d.extension || '.pdf');

  const messageErreur = e => (e && e.message) || String(e);

  /** Lecteur d'une page de dossier : (id, page) => payload, avec nouvelles tentatives. */
  function lecteurListe(fetchFn, droits, { tentatives = TENTATIVES, attendre = dormir } = {}) {
    return async (id, page, taille = TAILLE_PAGE) => {
      let derniere;
      for (let essai = 1; essai <= tentatives; essai++) {
        try {
          const r = await fetchFn(urlListe(id, page, droits, taille), { credentials: 'include', cache: 'no-store' });
          if (!r.ok) throw new Error('HTTP ' + r.status);
          const j = await r.json();
          if (!j || !j.payload) {
            throw new Error('réponse sans payload (code ' + ((j && j.responseCode) ?? '?') + ', ' +
              ((j && j.msg) || 'pas de message') + ')');
          }
          return j.payload;
        } catch (e) {
          derniere = e;
          if (essai < tentatives) await attendre(ATTENTES_MS[essai - 1] ?? 5000);
        }
      }
      throw derniere;
    };
  }

  /**
   * Sous-dossiers d'une page : tout objet du payload (hors docs et directory) qui porte un
   * idArbo autre que celui du dossier et de son père.
   */
  function sousDossiers(payload, id) {
    const pere = payload && payload.directory && payload.directory.pere;
    const trouves = new Map();
    const vus = new Set();
    const parcourir = (o, profondeur) => {
      if (!o || typeof o !== 'object' || profondeur > 6 || vus.has(o)) return;
      vus.add(o);
      if (o.idArbo && o.idArbo !== id && o.idArbo !== pere &&
          (!o.type || o.type === 'DOSSIER') && (!o.pere || o.pere === id)) {
        if (!trouves.has(o.idArbo)) trouves.set(o.idArbo, o);
        return;
      }
      for (const k of Object.keys(o)) {
        if (profondeur === 0 && (k === 'docs' || k === 'directory')) continue;
        parcourir(o[k], profondeur + 1);
      }
    };
    parcourir(payload, 0);
    return trouves;
  }

  /**
   * Lit toutes les pages d'un dossier. On continue tant qu'une page apporte au moins un document
   * nouveau. Observé sur le site : les pages sont numérotées à partir de 1 (la page 0 renvoie la
   * page 1), une page au-delà de la dernière renvoie la dernière page (donc des doublons, qui
   * arrêtent la lecture), et documentsCount est le nombre de documents de la page renvoyée, pas
   * celui du dossier : on ne s'y fie pas.
   *
   * Si le dossier compte un multiple exact de la taille de page (un plafond possible), on relit
   * aussi une grande page (resultNumber = 1000) et on garde ce qu'elle apporte de nouveau.
   *
   * Si la page 1 est illisible, on retente par pages de 10 ; si elle l'est encore, le dossier
   * échoue. Une page suivante illisible rend le dossier partiel
   * (erreur dans `partiel`), avec les documents déjà lus.
   */
  async function lireDossier(lire, id) {
    const docs = new Map();
    const sous = new Map();
    let directory = null;
    let pages = 0;
    let partiel = null;
    const essais = [];
    const prendre = p => {
      if (p.directory && !directory) directory = p.directory;
      for (const [sid, o] of sousDossiers(p, id)) if (!sous.has(sid)) sous.set(sid, o);
      let nouveaux = 0;
      for (const d of Array.isArray(p.docs) ? p.docs : []) {
        const k = cleDoc(d);
        if (k && !docs.has(k)) { docs.set(k, d); nouveaux++; }
      }
      return nouveaux;
    };
    const parcourirPages = async (premiere, taille, nom) => {
      for (let page = premiere; page < premiere + PAGES_MAX; page++) {
        let p;
        try {
          p = await lire(id, page, taille);
        } catch (e) {
          if (nom !== 'normal') { essais.push(nom + ' : ' + messageErreur(e)); return; }
          if (!docs.size && !directory) throw e;
          partiel = partiel || ('page ' + page + ' : ' + messageErreur(e));
          return;
        }
        pages++;
        const n = prendre(p);
        if (n && nom !== 'normal') essais.push(nom + ' : +' + n);
        if (n === 0) return;
      }
    };
    const suspect = () => docs.size > 0 && docs.size % TAILLE_PAGE === 0;
    try {
      await parcourirPages(1, TAILLE_PAGE, 'normal');
    } catch (e) {
      // le serveur échoue parfois sur une page de 50 : on retente par pages de 10
      try { await parcourirPages(1, PETITE_PAGE, 'normal'); } catch (e2) { throw e; }
      essais.push('pages de ' + PETITE_PAGE);
    }
    if (suspect()) await parcourirPages(1, GRANDE_PAGE, 'grande page');
    return { directory, docs, sous, pages, partiel, essais, suspect: suspect() };
  }

  /** Remonte de dossier père en dossier père jusqu'au plus haut dossier lisible. */
  async function trouverRacine(lire, depart) {
    let courant = depart;
    let p = await lire(courant, 1);
    for (let i = 0; i < REMONTEE_MAX; i++) {
      const pere = p.directory && p.directory.pere;
      if (!pere || pere === courant) break;
      let haut;
      try { haut = await lire(pere, 1); } catch (e) { break; }
      if (!haut || !haut.directory) break;
      courant = pere;
      p = haut;
    }
    return { id: courant, directory: p.directory || null };
  }

  /**
   * Parcourt l'arbre depuis la racine. Renvoie les dossiers lus, les documents (clé -> document,
   * chemin du dossier, idArbo), les dossiers en échec et les anomalies (dossier qui compte un
   * multiple exact de la taille de page, même en grande page : un plafond possible).
   */
  async function parcourir(lire, racine, journal = () => {}) {
    const dossiers = new Map();
    const docs = new Map();
    const echecs = [];
    const anomalies = [];
    const visites = new Set();
    const visiter = async (id, chemin, pere) => {
      if (visites.has(id)) return;
      visites.add(id);
      let r;
      try {
        r = await lireDossier(lire, id);
      } catch (e) {
        echecs.push({ idArbo: id, chemin, erreur: messageErreur(e) });
        journal('Dossier illisible : ' + chemin + ' (' + messageErreur(e) + ')', 'warn');
        return;
      }
      const dir = r.directory || {};
      if (r.partiel) {
        echecs.push({ idArbo: id, chemin, erreur: 'lecture partielle, ' + r.partiel });
        journal('Dossier lu en partie : ' + chemin + ' (' + r.partiel + ')', 'warn');
      }
      dossiers.set(id, {
        idArbo: id, chemin, nom: dir.nom ?? null, nomGed: dir.nomGed ?? null,
        pere: dir.pere ?? pere ?? null, documents: r.docs.size,
      });
      if (r.suspect) {
        anomalies.push(chemin + ' : exactement ' + r.docs.size + ' documents, peut-être plafonné (à vérifier sur le site)');
      }
      for (const [k, d] of r.docs) if (!docs.has(k)) docs.set(k, { d, chemin, idArbo: id });
      journal(chemin + ' : ' + r.docs.size + ' doc(s) en ' + r.pages + ' requête(s), ' + r.sous.size + ' sous-dossier(s)' +
        (r.essais.length ? ' [' + r.essais.join(', ') + ']' : ''));
      const noms = new Set();
      for (const [sid, o] of r.sous) {
        let nom = nettoyer(o.nom || o.nomGed);
        for (let n = 2; noms.has(nom); n++) nom = nettoyer(o.nom || o.nomGed) + ' (' + n + ')';
        noms.add(nom);
        await visiter(sid, chemin + '/' + nom, id);
      }
    };
    await visiter(racine.id, nettoyer(racine.directory && racine.directory.nom), null);
    return { dossiers, docs, echecs, anomalies };
  }

  const champsDoc = (d, chemin, idArbo) => ({
    chemin, nom: d.nom ?? null, nomGed: d.nomGed ?? null, extension: d.extension ?? null,
    size: d.size ?? null, dateUpload: d.dateUpload ?? null, dateCreated: d.dateCreated ?? null,
    emplacement: d.emplacement ?? null, guid: d.guid ?? null, idArbo,
    source: d.source ?? null, droits: d.droits ?? null,
  });

  /**
   * Compare l'état en ligne à l'inventaire précédent. Renvoie les entrées du nouvel inventaire
   * (clé -> entrée), la liste des clés à télécharger avec leur motif, et les changements.
   * Un document absent en ligne n'est marqué disparu que si son dossier a bien été lu (ou si
   * aucun dossier n'est en échec) : un dossier illisible ne fait rien disparaître.
   */
  function comparer(precedent, enLigne, maintenant) {
    const anciens = new Map();
    for (const e of (precedent && precedent.documents) || []) {
      const k = cleDoc(e);
      if (k) anciens.set(k, e);
    }
    const entrees = new Map();
    const aTelecharger = [];
    const changements = { nouveaux: [], modifies: [], repris: [], deplaces: [], disparus: [], reapparus: [] };
    for (const [k, { d, chemin, idArbo }] of enLigne.docs) {
      const a = anciens.get(k);
      const e = {
        ...champsDoc(d, chemin, idArbo),
        fichier: a ? a.fichier ?? null : null,
        zip: a ? a.zip ?? null : null,
        telechargeLe: a ? a.telechargeLe ?? null : null,
        premiereVue: a ? a.premiereVue ?? maintenant : maintenant,
        disparuLe: null,
      };
      entrees.set(k, e);
      if (!a) {
        changements.nouveaux.push(k); aTelecharger.push({ cle: k, motif: 'nouveau' });
        continue;
      }
      if (a.disparuLe) changements.reapparus.push(k);
      if (a.chemin !== chemin) changements.deplaces.push({ cle: k, avant: a.chemin });
      if (!a.telechargeLe) {
        changements.repris.push(k); aTelecharger.push({ cle: k, motif: 'repris' });
      } else if (a.size !== e.size || a.dateUpload !== e.dateUpload) {
        changements.modifies.push(k); aTelecharger.push({ cle: k, motif: 'modifié' });
        // tant que la nouvelle version n'est pas reçue, l'entrée compte comme non téléchargée :
        // un échec ou un arrêt la fera reprendre au passage suivant
        e.telechargeLe = null;
        e.zip = null;
      }
    }
    // dossiers lus en entier : ni illisibles, ni lus en partie
    const enEchec = new Set(enLigne.echecs.map(x => x.idArbo));
    const lus = new Set([...enLigne.dossiers.keys()].filter(id => !enEchec.has(id)));
    const sansEchec = enLigne.echecs.length === 0;
    for (const [k, a] of anciens) {
      if (entrees.has(k)) continue;
      const e = { ...a };
      if (!a.disparuLe && (sansEchec || lus.has(a.idArbo))) {
        e.disparuLe = maintenant;
        changements.disparus.push(k);
      }
      entrees.set(k, e);
    }
    return { entrees, aTelecharger, changements };
  }

  /** Chemin du fichier dans les zips, unique parmi tous les fichiers de l'inventaire. */
  function attribuerFichier(entree, entrees, cle) {
    const dejaPris = new Set();
    for (const [k, e] of entrees) if (k !== cle && e.fichier) dejaPris.add(e.fichier);
    if (entree.fichier && entree.fichier.startsWith(entree.chemin + '/') && !dejaPris.has(entree.fichier)) {
      return entree.fichier;
    }
    const ext = entree.extension || '.pdf';
    const base = entree.chemin + '/' + nettoyer(entree.nom || entree.nomGed);
    let f = base + ext;
    if (dejaPris.has(f) && entree.dateUpload) f = base + ' (' + nettoyer(entree.dateUpload.slice(0, 10)) + ')' + ext;
    for (let n = 2; dejaPris.has(f); n++) f = base + ' (' + n + ')' + ext;
    return f;
  }

  /** Télécharge un document, avec nouvelles tentatives. Renvoie { blob, alerte }. */
  async function telecharger(fetchFn, d, { tentatives = TENTATIVES, attendre = dormir, journal = () => {} } = {}) {
    let derniere;
    for (let essai = 1; essai <= tentatives; essai++) {
      try {
        const r = await fetchFn(urlFichier(d), { credentials: 'include', cache: 'no-store' });
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const blob = await r.blob();
        if (!blob.size) throw new Error('fichier vide');
        const type = (r.headers && r.headers.get && r.headers.get('content-type')) || '';
        if (/text\/html/i.test(type) && (await blob.slice(0, 5).text()) !== '%PDF-') {
          throw new Error('page HTML reçue au lieu du fichier (session expirée ?)');
        }
        const alerte = Number.isFinite(d.size) && d.size > 0 && blob.size !== d.size
          ? 'taille reçue ' + blob.size + ' octets, annoncée ' + d.size : null;
        return { blob, alerte };
      } catch (e) {
        derniere = e;
        if (essai < tentatives) {
          journal('  nouvelle tentative (' + (essai + 1) + '/' + tentatives + ') : ' + messageErreur(e), 'warn');
          await attendre(ATTENTES_MS[essai - 1] ?? 15000);
        }
      }
    }
    throw derniere;
  }

  /**
   * Vrai si un fichier de cette taille ferait dépasser tailleMax au lot en cours : on ferme alors
   * le lot avant de l'ajouter (un fichier plus gros que tailleMax fait un lot à lui seul).
   */
  function lotPlein(lot, taille, tailleMax) {
    return lot.taille > 0 && lot.taille + taille > tailleMax;
  }

  function construireInventaire({ entrees, racine, dossiers, maintenant, precedent }) {
    const documents = [...entrees.values()].sort((a, b) =>
      (a.chemin + '/' + a.nom).localeCompare(b.chemin + '/' + b.nom));
    return {
      format: FORMAT, version: VERSION, genereLe: maintenant,
      precedentDu: (precedent && precedent.genereLe) || null,
      racine: { idArbo: racine.id, nom: (racine.directory && racine.directory.nom) || null },
      dossiers: [...dossiers.values()].sort((a, b) => a.chemin.localeCompare(b.chemin)),
      documents,
    };
  }

  const tailleLisible = n => {
    if (!Number.isFinite(n)) return '?';
    if (n < 1024 * 1024) return Math.max(1, Math.round(n / 1024)) + ' Ko';
    return (n / 1024 / 1024).toFixed(1).replace('.', ',') + ' Mo';
  };

  /** Date ISO en heure locale lisible : 30/11/2026 à 19:47. */
  const dateLisible = iso => {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return String(iso);
    const p = n => String(n).padStart(2, '0');
    return p(d.getDate()) + '/' + p(d.getMonth() + 1) + '/' + d.getFullYear() + ' à ' +
      p(d.getHours()) + ':' + p(d.getMinutes());
  };

  /** Texte de nouveautes.txt. */
  function rapport({ maintenant, precedent, enLigne, entrees, changements, echecs, alertes, nonFaits, zips }) {
    const L = [];
    const ligneDoc = k => {
      const e = entrees.get(k);
      return '  - ' + e.chemin + '/' + (e.nom || e.nomGed) + (e.extension || '') +
        ' (mis en ligne le ' + (e.dateUpload || '?').slice(0, 10) + ', ' + tailleLisible(e.size) + ')';
    };
    const section = (titre, liste, f) => {
      L.push('', titre + ' : ' + liste.length);
      for (const x of liste) L.push(f(x));
    };
    L.push('Synchronisation MyCitya du ' + dateLisible(maintenant));
    L.push(precedent
      ? 'Mode incrémental, inventaire précédent du ' + dateLisible(precedent.genereLe)
      : 'Mode complet (pas d\'inventaire précédent)');
    L.push('Dossiers lus : ' + enLigne.dossiers.size + ', documents en ligne : ' + enLigne.docs.size);
    if (zips.length) L.push('Zips produits : ' + zips.join(', '));
    section('Nouveaux documents', changements.nouveaux, ligneDoc);
    section('Documents modifiés (taille ou date changée)', changements.modifies, ligneDoc);
    section('Documents repris (en échec au passage précédent)', changements.repris, ligneDoc);
    section('Documents déplacés', changements.deplaces, x => ligneDoc(x.cle) + ', avant dans ' + x.avant);
    section('Documents réapparus', changements.reapparus, ligneDoc);
    section('Documents disparus du site (gardés dans l\'inventaire)', changements.disparus, ligneDoc);
    section('Échecs de téléchargement (retentés au prochain passage)', echecs,
      x => ligneDoc(x.cle) + ' : ' + x.erreur);
    section('Non téléchargés (arrêt demandé, retentés au prochain passage)', nonFaits, ligneDoc);
    section('Alertes de taille', alertes, x => ligneDoc(x.cle) + ' : ' + x.alerte);
    section('Dossiers illisibles ou lus en partie (rien n\'y est marqué disparu ; relancer le script)', enLigne.echecs,
      x => '  - ' + x.chemin + ' : ' + x.erreur);
    section('Dossiers à vérifier', enLigne.anomalies, x => '  - ' + x);
    return L.join('\n') + '\n';
  }

  const horodatage = date => {
    const p = n => String(n).padStart(2, '0');
    return date.getFullYear() + '-' + p(date.getMonth() + 1) + '-' + p(date.getDate()) + '_' +
      p(date.getHours()) + 'h' + p(date.getMinutes());
  };

  /** Lit un inventaire depuis le texte d'un fichier JSON ; lève une erreur s'il n'en est pas un. */
  function lireInventaire(texte) {
    const inv = JSON.parse(texte);
    if (!inv || inv.format !== FORMAT || !Array.isArray(inv.documents)) {
      throw new Error('ce fichier n\'est pas un inventaire MyCitya');
    }
    if (inv.version > VERSION) throw new Error('inventaire d\'une version plus récente du script');
    return inv;
  }

  const lib = {
    nettoyer, cleDoc, urlListe, urlFichier, lecteurListe, sousDossiers, lireDossier, trouverRacine,
    parcourir, comparer, attribuerFichier, telecharger, lotPlein, construireInventaire, rapport,
    horodatage, lireInventaire, TAILLE_PAGE, GRANDE_PAGE, TAILLE_MAX_ZIP, FORMAT, VERSION,
  };

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = lib;
    return;
  }

  // ---------------------------------------------------------------- navigateur

  const PREFIXE = '[MyCitya]';

  /** Petit panneau en haut à droite de la page : messages, boutons, progression. */
  function creerPanneau() {
    document.getElementById('mycitya-sync')?.remove();
    const p = document.createElement('div');
    p.id = 'mycitya-sync';
    p.style.cssText = 'position:fixed;top:12px;right:12px;z-index:2147483647;width:380px;' +
      'max-height:80vh;overflow:auto;background:#fff;color:#222;border:2px solid #1d3c78;' +
      'border-radius:8px;padding:12px;font:14px/1.4 sans-serif;box-shadow:0 4px 16px rgba(0,0,0,.3)';
    p.innerHTML = '<div style="font-weight:bold;margin-bottom:6px">Synchronisation MyCitya</div>' +
      '<div data-r="etat"></div><div data-r="boutons" style="margin-top:8px"></div>' +
      '<div data-r="journal" style="margin-top:8px;font-size:12px;color:#555"></div>';
    document.body.appendChild(p);
    const q = r => p.querySelector('[data-r="' + r + '"]');
    const bouton = (texte, action) => {
      const b = document.createElement('button');
      b.textContent = texte;
      b.style.cssText = 'display:block;width:100%;margin:4px 0;padding:6px;cursor:pointer';
      b.onclick = action;
      q('boutons').appendChild(b);
      return b;
    };
    return {
      etat: t => { q('etat').textContent = t; },
      ligne: t => {
        const d = document.createElement('div');
        d.textContent = t;
        q('journal').prepend(d);
        while (q('journal').childNodes.length > 8) q('journal').lastChild.remove();
      },
      bouton,
      viderBoutons: () => { q('boutons').innerHTML = ''; },
      fermer: () => p.remove(),
    };
  }

  function chargerJSZip() {
    if (window.JSZip) return Promise.resolve(window.JSZip);
    return new Promise((ok, ko) => {
      const s = document.createElement('script');
      s.src = JSZIP_URL;
      s.onload = () => ok(window.JSZip);
      s.onerror = () => ko(new Error('impossible de charger JSZip depuis ' + JSZIP_URL));
      document.head.appendChild(s);
    });
  }

  /** Demande l'inventaire précédent (fichier .json, ou un zip qui contient inventaire.json). */
  function demanderInventaire(panneau, JSZip) {
    return new Promise(resolve => {
      const entree = document.createElement('input');
      entree.type = 'file';
      entree.accept = '.json,.zip,application/json,application/zip';
      entree.style.display = 'none';
      document.body.appendChild(entree);
      panneau.etat('Choisis l\'inventaire du passage précédent (inventaire.json, ou le dernier ' +
        'zip téléchargé). La première fois, il n\'y en a pas : tout sera téléchargé.');
      entree.onchange = async () => {
        const f = entree.files && entree.files[0];
        if (!f) return;
        try {
          let texte;
          if (/\.zip$/i.test(f.name)) {
            const z = await JSZip.loadAsync(f);
            const e = z.file('inventaire.json');
            if (!e) throw new Error('pas de inventaire.json dans ce zip');
            texte = await e.async('string');
          } else {
            texte = await f.text();
          }
          const inv = lireInventaire(texte);
          entree.remove();
          resolve(inv);
        } catch (e) {
          panneau.etat('Fichier refusé : ' + messageErreur(e) + '. Choisis un autre fichier.');
        }
      };
      panneau.bouton('Choisir l\'inventaire précédent…', () => entree.click());
      panneau.bouton('Première fois : tout télécharger', () => { entree.remove(); resolve(null); });
    });
  }

  /** Requêtes de listage déjà faites par la page : on en tire un id de dossier et les droits. */
  function requetesObservees() {
    const res = [];
    for (const e of performance.getEntriesByType('resource')) {
      if (!e.name.includes(API_LISTE)) continue;
      try {
        const u = new URL(e.name, location.href);
        if (u.searchParams.get('id')) res.push({ id: u.searchParams.get('id'), droits: u.searchParams.get('droits') });
      } catch (err) { /* URL illisible : ignorée */ }
    }
    return res.reverse();
  }

  function lireStockage() {
    try { return JSON.parse(localStorage.getItem(CLE_STOCKAGE) || '{}'); } catch (e) { return {}; }
  }

  function ecrireStockage(v) {
    try { localStorage.setItem(CLE_STOCKAGE, JSON.stringify(v)); } catch (e) { /* stockage refusé */ }
  }

  function telechargerBlob(blob, nom) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = nom;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 60000);
  }

  async function principal() {
    const journal = (t, niveau = 'log') => { console[niveau](PREFIXE + ' ' + t); };
    if (!/(^|\.)citya\.com$/.test(location.hostname)) {
      console.error(PREFIXE + ' Ce script se lance depuis une page de my.citya.com (connecté).');
      return;
    }
    const panneau = creerPanneau();
    const dire = (t, niveau) => { journal(t, niveau); panneau.ligne(t); };
    try {
      panneau.etat('Chargement de JSZip…');
      const JSZip = await chargerJSZip();

      // 1. inventaire précédent
      const precedent = await demanderInventaire(panneau, JSZip);
      panneau.viderBoutons();
      dire(precedent
        ? 'Mode incrémental : inventaire du ' + dateLisible(precedent.genereLe) + ', ' + precedent.documents.length + ' document(s)'
        : 'Mode complet : tout sera téléchargé');

      // 2. dossier de départ et droits
      const observees = requetesObservees();
      const stocke = lireStockage();
      const droits = (observees.find(o => o.droits) || {}).droits || stocke.droits || DROITS_PAR_DEFAUT;
      const lire = lecteurListe(fetch.bind(window), droits);
      const candidats = [
        precedent && precedent.racine && precedent.racine.idArbo,
        ...observees.map(o => o.id),
        stocke.racine,
      ].filter(Boolean);
      let racine = null;
      for (const id of [...new Set(candidats)]) {
        try { racine = await trouverRacine(lire, id); break; } catch (e) { journal('Départ ' + id + ' refusé : ' + messageErreur(e), 'warn'); }
      }
      if (!racine) {
        const id = prompt('Je ne trouve pas de dossier de départ. Ouvre un dossier dans la page ' +
          'Documents et relance le script, ou colle ici l\'id d\'un dossier (onglet Réseau, ' +
          'requête SearchArborescenceContentServlet, paramètre id) :');
        if (!id) throw new Error('pas de dossier de départ');
        racine = await trouverRacine(lire, id.trim());
      }
      ecrireStockage({ racine: racine.id, droits });
      dire('Racine : ' + ((racine.directory && racine.directory.nom) || racine.id));

      // 3. parcours
      panneau.etat('Parcours des dossiers…');
      const enLigne = await parcourir(lire, racine, t => { journal(t); panneau.ligne(t); });
      dire(enLigne.dossiers.size + ' dossier(s), ' + enLigne.docs.size + ' document(s) en ligne');
      for (const a of enLigne.anomalies) journal('À vérifier : ' + a, 'warn');

      // 4. comparaison
      const debut = new Date();
      const maintenant = debut.toISOString();
      const stamp = horodatage(debut);
      const { entrees, aTelecharger, changements } = comparer(precedent, enLigne, maintenant);
      dire(aTelecharger.length + ' document(s) à télécharger (' + changements.nouveaux.length +
        ' nouveau(x), ' + changements.modifies.length + ' modifié(s), ' + changements.repris.length +
        ' repris), ' + changements.disparus.length + ' disparu(s)');

      // 5. téléchargement, en zips successifs
      let arret = false;
      panneau.bouton('Arrêter (les fichiers déjà reçus sont gardés)', () => { arret = true; });
      const echecs = [], alertes = [], nonFaits = [], zips = [];
      let lot = { zip: new JSZip(), taille: 0, n: 0 };
      const nomLot = () => 'mycitya_' + stamp + '_' + String(zips.length + 1).padStart(2, '0') + '.zip';
      const inventaireCourant = () =>
        construireInventaire({ entrees, racine, dossiers: enLigne.dossiers, maintenant, precedent });
      const fermerLot = async (texteRapport) => {
        if (!lot.n && !texteRapport) return;
        const nom = nomLot();
        // l'inventaire de chaque zip est à jour de ce qui est déjà téléchargé : si la suite
        // échoue, le dernier zip reçu sert d'inventaire pour relancer
        lot.zip.file('inventaire.json', JSON.stringify(inventaireCourant(), null, 1));
        if (texteRapport) lot.zip.file('nouveautes.txt', texteRapport);
        panneau.etat('Construction de ' + nom + '…');
        const blob = await lot.zip.generateAsync({ type: 'blob', compression: 'STORE' });
        telechargerBlob(blob, nom);
        zips.push(nom);
        dire('Zip téléchargé : ' + nom + ' (' + lot.n + ' fichier(s), ' + tailleLisible(lot.taille) + ')');
        lot = { zip: new JSZip(), taille: 0, n: 0 };
      };
      for (const [i, { cle }] of aTelecharger.entries()) {
        const e = entrees.get(cle);
        if (arret) { nonFaits.push(cle); continue; }
        panneau.etat('Téléchargement ' + (i + 1) + '/' + aTelecharger.length);
        try {
          const { blob, alerte } = await telecharger(fetch.bind(window), e, { journal });
          if (alerte) { alertes.push({ cle, alerte }); journal('Alerte : ' + e.nom + ' : ' + alerte, 'warn'); }
          if (lotPlein(lot, blob.size, TAILLE_MAX_ZIP)) await fermerLot(null);
          const fichier = attribuerFichier(e, entrees, cle);
          lot.zip.file(fichier, blob);
          lot.taille += blob.size;
          lot.n++;
          e.fichier = fichier;
          e.zip = nomLot();
          e.telechargeLe = maintenant;
          dire((i + 1) + '/' + aTelecharger.length + ' ' + fichier);
        } catch (err) {
          echecs.push({ cle, erreur: messageErreur(err) });
          dire('Échec : ' + e.chemin + '/' + e.nom + ' : ' + messageErreur(err), 'warn');
        }
        await dormir(PAUSE_MS);
      }

      // 6. dernier zip (avec nouveautes.txt) et inventaire à part
      const texte = rapport({
        maintenant, precedent, enLigne, entrees, changements, echecs, alertes, nonFaits,
        zips: [...zips, nomLot()],
      });
      await fermerLot(texte);
      const inv = inventaireCourant();
      const nomInventaire = 'mycitya_inventaire_' + stamp + '.json';
      const telechargerInventaire = () => telechargerBlob(
        new Blob([JSON.stringify(inv, null, 1)], { type: 'application/json' }), nomInventaire);
      // Firefox peut ignorer un téléchargement lancé juste après un autre : on attend un peu, et
      // un bouton permet de le relancer (un clic est toujours accepté)
      await dormir(2000);
      telechargerInventaire();
      console.log(PREFIXE + ' Nouveautés :\n' + texte);
      panneau.viderBoutons();
      panneau.bouton('Télécharger à nouveau l\'inventaire (.json)', telechargerInventaire);
      panneau.bouton('Fermer', () => panneau.fermer());
      panneau.etat('Terminé : ' + zips.length + ' zip(s), ' + (aTelecharger.length - echecs.length - nonFaits.length) +
        ' fichier(s), ' + echecs.length + ' échec(s), ' + enLigne.echecs.length + ' dossier(s) illisible(s). ' +
        'Garde ' + nomInventaire + ' pour le prochain passage (si tu ne l\'as pas reçu, clique ci-dessous, ' +
        'ou garde le dernier zip : il contient le même inventaire). Détail dans nouveautes.txt ' +
        '(dernier zip) et dans la console.');
      if (echecs.length) {
        console.warn(PREFIXE + ' Échecs (retentés au prochain passage) :\n' +
          echecs.map(x => '  ' + entrees.get(x.cle).chemin + '/' + entrees.get(x.cle).nom + ' : ' + x.erreur).join('\n'));
      }
    } catch (e) {
      panneau.viderBoutons();
      panneau.bouton('Fermer', () => panneau.fermer());
      panneau.etat('Erreur : ' + messageErreur(e));
      console.error(PREFIXE + ' Erreur', e);
    }
  }

  principal();
})();
