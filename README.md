# Ynov Basket – Plateforme Python (Flask)

Projet conforme au cahier des charges : login/inscription obligatoires, vues **Joueurs**, **Équipes**, **Matchs**, pages de détail cliquables (joueur, équipe, match). Données consommées depuis l’API **balldontlie**.

## ⚙️ Prérequis
- Python 3.10+
- (Optionnel) Créer un virtualenv

## 🚀 Lancer en local
```bash
cd ynov-basket
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
python app.py
# Ouvrir http://localhost:5000
```
Créez un compte (inscription), puis connectez-vous. La page d’accueil **Joueurs** sera accessible une fois connecté.

## 🧭 Navigation
- **Joueurs** : cartes prénom + nom (pagination). Cliquez pour voir toutes les infos du joueur (sans l’ID) et une carte Équipe menant à la page équipe.
- **Équipes** : cartes pour les 30 équipes NBA. Page équipe : toutes les infos (sans l’ID) + cartes des joueurs de l’équipe (cliquables).
- **Matchs** : cartes « HOME_ABR VS VIS_ABR – JJ/MM/AAAA » (pagination). Page match : toutes les infos (sans l’ID) + deux cartes équipes cliquables.

## 🔐 Sécurité & sessions
- Hash des mots de passe via Werkzeug.
- Accès au contenu protégé par session (login requis).
- Modifiez `SECRET_KEY` dans `app.py` pour votre environnement.

## 🛠️ Personnalisation
- CSS minimal dans `static/styles.css` (vous pouvez utiliser n’importe quel framework CSS, la forme n’est pas notée).
- Paramètres `PER_PAGE`, `CACHE_TTL`, etc. dans `app.py`.

## 🧪 Astuces API
- Base : `https://www.balldontlie.io/api/v1`
- Pagination supportée (paramètres `page`, `per_page`).
- Pour les matchs, vous pouvez choisir `season` dans l’UI (ex : 2024).
