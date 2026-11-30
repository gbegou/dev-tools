# Synchronisation des documents MyCitya

`mycitya_sync.js` récupère les documents de l'extranet MyCitya (my.citya.com) d'une copropriété :
il parcourt tous les dossiers et sous-dossiers, page par page, et télécharge les fichiers dans des
zips rangés par dossier. Il tient un inventaire (`inventaire.json`) : au passage suivant, il ne
télécharge que ce qui est nouveau, modifié ou en échec la dernière fois.

Le script s'exécute dans le navigateur, avec la session MyCitya ouverte : il ne contient ni
identifiant, ni mot de passe, ni cookie.

## Mode d'emploi

1. Ouvrir [my.citya.com](https://my.citya.com), se connecter, aller dans **Documents** et cliquer
   sur un dossier (n'importe lequel : le script s'en sert pour trouver l'arborescence).
2. Ouvrir les outils de développement avec **F12**, onglet **Console**.
3. La première fois, Firefox refuse le collage : taper `autoriser le collage` puis Entrée.
4. Copier tout le contenu de [`mycitya_sync.js`](mycitya_sync.js) (bouton « Raw », puis Ctrl+A,
   Ctrl+C), le coller dans la console et valider avec Entrée.
5. Un panneau s'ouvre en haut à droite de la page :
   - **Première fois : tout télécharger** s'il n'y a pas d'inventaire ;
   - sinon **Choisir l'inventaire précédent…** et choisir le dernier
     `mycitya_inventaire_<date>.json` (ou, à défaut, le dernier zip téléchargé : il contient
     aussi l'inventaire).
6. Laisser tourner sans fermer l'onglet. Le panneau et la console suivent l'avancement ; le bouton
   **Arrêter** termine proprement avec les fichiers déjà reçus.
7. À la fin, le navigateur a téléchargé :
   - `mycitya_<date>_01.zip`, `_02.zip`… : les documents, rangés par dossier, en zips d'au plus
     150 Mo (un seul gros zip dépasse ce que Firefox sait construire en mémoire) ;
   - `mycitya_inventaire_<date>.json` : **à garder** pour le prochain passage (par exemple dans
     le Drive du conseil syndical). S'il n'arrive pas, le bouton « Télécharger à nouveau
     l'inventaire » du panneau le relance ; à défaut, le dernier zip contient le même
     `inventaire.json` et peut être choisi à sa place au passage suivant.

   Le dernier zip contient `nouveautes.txt` : documents nouveaux, modifiés, déplacés, disparus du
   site, échecs de téléchargement et dossiers à vérifier. Si Firefox demande l'autorisation de télécharger
   plusieurs fichiers, l'accepter.

### Variante : une ligne à coller (ou un marque-page)

Au lieu de copier tout le fichier, on peut coller à l'étape 4 cette ligne, qui charge le script
depuis le dépôt (par jsDelivr, qui le sert depuis GitHub) :

```js
s = document.createElement('script'); s.src = 'https://cdn.jsdelivr.net/gh/gbegou/dev-tools@main/mycitya/mycitya_sync.js'; document.head.appendChild(s);
```

Ou en faire un marque-page : nouveau marque-page dans Firefox, avec pour adresse

```
javascript:(()=>{const s=document.createElement('script');s.src='https://cdn.jsdelivr.net/gh/gbegou/dev-tools@main/mycitya/mycitya_sync.js?'+Date.now();document.head.appendChild(s)})()
```

puis cliquer dessus depuis la page Documents (plus besoin de F12, sauf pour suivre la console).

- jsDelivr garde la version de `main` en cache jusqu'à quelques heures : juste après une mise à
  jour du dépôt, l'ancienne version peut encore être servie.
- Si la console affiche une erreur « Content-Security-Policy » (le site refuse le script), revenir
  au copier-coller du fichier.
- Ces deux variantes exécutent ce qui est dans le dépôt au moment du chargement : n'y mettre que du
  code relu.

Lancer le script de temps en temps (une fois par mois par exemple) suffit à garder une copie à
jour.

## Ce qu'il faut savoir

- **Problème connu (30/11/2026)** : les dossiers Factures annuels s'arrêtaient à 50 documents alors
  que le site en affiche une dizaine de pages. La relecture en une page de 1000 est censée le
  contourner, mais ce n'est pas vérifié sur le site ; la façon dont le site pagine ces dossiers
  reste à éclaircir (requête envoyée au clic sur la page 3, dans l'onglet Réseau). En attendant,
  ces dossiers peuvent être incomplets : ils sont signalés « à vérifier » à la fin.

- **Échecs** : un fichier qui n'arrive pas est retenté 3 fois (le serveur coupe parfois les gros
  fichiers). S'il échoue encore, il est listé dans `nouveautes.txt` et dans la console, et il est
  retenté automatiquement au passage suivant.
- **Interruption** : chaque zip contient l'inventaire à jour de ce qui est déjà téléchargé. Si le
  script s'arrête en route (onglet fermé, session expirée), choisir le dernier zip reçu au
  passage suivant : seul le reste sera téléchargé.
- **Documents disparus** : un document retiré du site reste dans l'inventaire, marqué
  `disparuLe`. Un dossier illisible ne fait rien disparaître.
- **Doublons** : deux documents de même nom dans un dossier sont gardés tous les deux, le second
  avec sa date de mise en ligne dans le nom.
- **Pagination** : un dossier est lu par pages de 50 jusqu'à ce qu'une page n'apporte plus rien
  (au-delà de la dernière, le site renvoie la dernière page). Si un dossier compte pile 50, 100…
  documents, le script le relit en une page de 1000 ; s'il en compte encore un multiple de 50, il
  le signale comme « à vérifier ». Une page
  refusée par le serveur est retentée, puis relue par pages de 10 ; un dossier lu en partie est
  signalé et ne fait rien disparaître de l'inventaire.
- **Dossier de départ** : le script le trouve dans les requêtes déjà faites par la page, sinon
  dans l'inventaire, sinon il le demande. La racine est trouvée en remontant les dossiers parents.

## Diagnostic

Si un dossier semble incomplet (signalé « à vérifier », ou moins de documents que sur le site),
[`diagnostic_pages.js`](diagnostic_pages.js) montre comment le site pagine : cliquer sur ce dossier
(et sur sa page 2) dans la page Documents, puis coller le script dans la console. Il affiche les
requêtes de la page et un tableau des documents reçus selon la page et la taille de page demandées.

## Inventaire

`inventaire.json` contient la racine, les dossiers (chemin, nombre de documents trouvés) et, pour chaque document : `chemin` (dossier), `nom`, `nomGed`, `extension`, `size`,
`dateUpload`, `dateCreated`, `emplacement`, `guid`, `idArbo` (dossier), `source`, `droits`,
`fichier` (chemin dans les zips), `zip`, `telechargeLe`, `premiereVue`, `disparuLe`. Un document
est identifié par son `emplacement` (à défaut son `guid`) ; il est retéléchargé si sa taille ou
sa date de mise en ligne change.

## Tests

```sh
node --test mycitya/*.test.js
```

Les tests simulent l'extranet : pagination (dossiers de plus de 50 documents, pages plafonnées
par le serveur, paramètre de page ignoré), arborescence, comparaison d'inventaires, nouvelles
tentatives et découpage en zips.
