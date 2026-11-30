// Diagnostic de la pagination de MyCitya, à coller dans la console après avoir cliqué sur un
// dossier qui a beaucoup de documents (un dossier Factures annuel par exemple), et si possible sur
// sa page 2 dans la page. Affiche les requêtes faites par la page pour ce dossier, puis un tableau :
// documents annoncés et reçus selon le numéro de page et la taille de page demandés.
(async () => {
  const API = '/V5/webservice/gedservice/SearchArborescenceContentServlet';
  const vues = performance.getEntriesByType('resource').map(e => e.name)
    .filter(u => u.includes(API)).map(u => new URL(u, location.href));
  if (!vues.length) { console.log('Clique d\'abord sur un dossier dans la page Documents.'); return; }
  const derniere = vues[vues.length - 1];
  const id = derniere.searchParams.get('id');
  const droits = derniere.searchParams.get('droits') || 'Conseil syndical';
  console.log('Requêtes faites par la page pour ce dossier :');
  for (const u of vues.filter(v => v.searchParams.get('id') === id)) {
    console.log('  ' + [...u.searchParams].filter(([k]) => k !== 'id').map(([k, v]) => k + '=' + v).join(' '));
  }
  const essai = async (page, n) => {
    const q = new URLSearchParams({ cabinet: 'true', droits, id, page, resultNumber: n, sortName: 'DESCENDING_DATE', toJson: 'true' });
    try {
      const j = await (await fetch(API + '?' + q, { credentials: 'include' })).json();
      const d = (j.payload && j.payload.docs) || [];
      return { page, resultNumber: n, code: j.responseCode, annonces: j.payload && j.payload.directory && j.payload.directory.documentsCount,
        recus: d.length, premier: d[0] && d[0].nom, dernier: d.length ? d[d.length - 1].nom : '', msg: j.msg };
    } catch (e) { return { page, resultNumber: n, erreur: String(e) }; }
  };
  const res = [];
  for (const [p, n] of [[0, 50], [1, 50], [2, 50], [3, 50], [1, 10], [2, 10], [1, 200], [1, 1000]]) res.push(await essai(p, n));
  console.table(res);
})();
