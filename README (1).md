# Veille patrimoine : destructions dans le monde

Carte interactive des atteintes au patrimoine (bombardements, pillages, démolitions, incendies, bilans, réactions), mise à jour par un script quotidien et validée à la main.

## Données de départ
`donnees.json` reprend les 129 lignes du tableau « Veille PPSC – Atteintes au patrimoine » (extraction du PDF du 30 nov. 2026), puis la collecte quotidienne ajoute ses propositions.

## Fonctionnement
1. **Chaque matin**, `collect.py` (lancé par GitHub Actions) lit des recherches Google Actualités en anglais et en français, plus quelques médias spécialisés, garde les articles qui parlent d'une atteinte à un bien culturel, et demande à Gemini de les trier et de les résumer en français.
2. Le résultat est écrit dans **`a_valider.json`** : ce sont des *propositions*, pas des faits validés.
3. Tu les relis dans l'onglet **À valider** de la carte (ou en modifiant `a_valider.json` : `"statut": "valide"` ou `"rejete"`).
4. `valider.py` verse les propositions validées dans **`donnees.json`**, que la carte lit à chaque ouverture.

## Fichiers
- `index.html` : la carte.
- `donnees.json` : événements et articles affichés (validés).
- `a_valider.json` : propositions en attente.
- `vus.json` : articles déjà examinés (évite de les renvoyer au modèle).
- `collect.py`, `valider.py`, `.github/workflows/veille.yml` : le circuit automatique.

## Limites
- Le script ne voit que ce que publient ses sources : il peut manquer des événements ou en proposer à tort. La relecture sert à ça.
- Les positions données par le modèle sont à vérifier avant de valider ; sans position certaine, le point n'est pas placé.
- Les frontières viennent de Natural Earth (convention unique) ; à vérifier pour les zones contestées.
