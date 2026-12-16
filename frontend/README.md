# RAG Université — interface

Nouvelle interface du système RAG universitaire. Le formulaire de connexion est
posé sur la photo du campus (`public/campus.png`) ; le reste de l'application
suit le langage visuel indigo / slate fourni dans `../*.jsx`.

## Stack

- React 19 + Vite
- Tailwind CSS v4 (`@tailwindcss/vite`)
- lucide-react (icônes)
- react-router-dom (routes protégées par rôle)

## Démarrage

Le backend FastAPI doit tourner sur le port 8000 :

```bash
# depuis la racine du projet
uvicorn backend.main:app --reload --port 8000
```

Puis, dans ce dossier :

```bash
npm install
npm run dev
```

Ouvrir <http://localhost:5173>. Vite proxifie `/api/*` vers
`http://127.0.0.1:8000` et retire le préfixe `/api`.

### Comptes de démonstration

| Rôle | Email | Mot de passe |
| --- | --- | --- |
| Administrateur | `admin@ensam.edu.ma` | `admin123` |
| Utilisateur | `user@ensam.edu.ma` | `user123` |

Les boutons de la page de connexion préremplissent le formulaire.

## Routes

| Route | Accès | Écran |
| --- | --- | --- |
| `/login` | public | Connexion |
| `/chat` | connecté | Nouvelle discussion |
| `/chat/:historyId` | connecté | Discussion existante |
| `/admin` | administrateur | Tableau de bord, utilisateurs, documents, paramètres |

## Fonctionnalités

### Connexion

- Authentification `POST /login` ; session JWT persistée dans `localStorage`
  (`rag_session_v2`) avant la navigation, donc un rechargement immédiat la
  conserve.
- Afficher / masquer le mot de passe, comptes de démonstration, bannière
  d'erreur si le backend est arrêté ou les identifiants invalides.

### Chat

- Historiques chargés depuis `GET /history`, messages depuis
  `GET /history/{id}/messages`.
- Envoi vers `POST /chat` : le backend retrouve les passages, génère la réponse
  et enregistre l'échange (création de la discussion si nécessaire).
- Cartes de sources (document, filière, encadrant, page) et aperçu des passages
  retrouvés pour la dernière réponse.
- Renommer / supprimer une discussion, modifier un message utilisateur (les
  messages suivants sont supprimés), supprimer un message.
- Bouton **Paramètres** : actif pour un administrateur, bloqué avec curseur
  `not-allowed` pour les autres rôles.

### Administration

- **Tableau de bord** : compteurs utilisateurs / documents / indexés / en attente
  et derniers documents.
- **Utilisateurs** : recherche, création, modification, suppression (son propre
  compte ne peut pas être supprimé).
- **Documents** : recherche, ajout d'un ou plusieurs PDF (métadonnées
  automatiques par IA ou manuelles), modification, remplacement du PDF,
  téléchargement, réindexation avec suivi de statut, suppression.
- **Paramètres** : profil du compte administrateur et déconnexion.

## Build

```bash
npm run build
npm run lint
```
