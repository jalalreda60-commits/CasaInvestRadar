# Casa Invest Radar

Application Android native (Kotlin + Jetpack Compose) et backend (FastAPI + PostgreSQL + worker indépendant) pour **rechercher et surveiller** les actions cotées à la Bourse de Casablanca. Interface en français, montants en MAD.

> **Outil de recherche et d’aide à la décision uniquement.** Aucune exécution d’ordre, aucun identifiant de courtier, aucun effet de levier, aucune garantie de rendement. Un score de 80/100 n’est **pas** une probabilité de gain de 80 %. Les règles de score sont des règles MVP configurables, pas des prédicteurs validés.

---

## 1. Chemin exact : du ZIP à l’APK installé

**Extraire le ZIP → pousser tout le contenu, y compris `.github/`, sur la branche par défaut du dépôt → déployer l’API et le worker → GitHub Settings → Secrets and variables → Actions → Variables → définir `API_BASE_URL` → Actions → Android APK → Run workflow → exécution réussie → Artifacts → CasaInvestRadar-APK → extraire et installer le `.apk`.**

Détail :

1. **Extraire** `CasaInvestRadar-GitHub.zip`. Le contenu est déjà à la racine du dépôt (`android/`, `backend/`, `.github/`, `scripts/`, `README.md`, `.gitignore`).
2. **Pousser** (le dossier `.github/` est caché : vérifiez qu’il est bien envoyé) :
   ```bash
   cd CasaInvestRadar-GitHub
   git init -b main
   git add -A
   git commit -m "Casa Invest Radar"
   git remote add origin https://github.com/<votre-compte>/<votre-depot>.git
   git push -u origin main
   ```
   Si vous utilisez l’upload web de GitHub, glissez le **contenu** du dossier (pas le ZIP) et vérifiez ensuite que `.github/workflows/android-apk.yml` et `android/gradle/wrapper/gradle-wrapper.jar` apparaissent dans le dépôt.
3. **Déployer l’API et le worker** sur un hôte toujours allumé avec HTTPS (voir §4). Vérifiez `https://<votre-api>/health`.
4. **GitHub → Settings → Secrets and variables → Actions → onglet Variables → New repository variable** : `API_BASE_URL` = `https://<votre-api>` (sans `/` final). Les valeurs HTTP, `localhost`, loopback (`127.*`, `::1`, `10.0.2.2`) et les valeurs d’exemple sont **refusées** par le workflow.
5. **Actions → Android APK → Run workflow** (type `debug` par défaut).
6. Ouvrez l’exécution **réussie** → section **Artifacts** → téléchargez **CasaInvestRadar-APK** → extrayez `CasaInvestRadar-debug.apk` → installez-le sur Android 8.0+ (autorisez l’installation depuis cette source).

Le workflow exécute d’abord les tests backend (pytest sur PostgreSQL 16) puis les tests unitaires Android ; **si un contrôle échoue, aucun APK n’est publié**. Un test ignoré (SKIPPED) fait aussi échouer le workflow.

### Construire sans serveur
Laissez `API_BASE_URL` non définie et lancez le workflow : l’APK s’installe et affiche **« Serveur non configuré »**. Il n’affiche **jamais** de cours de démonstration.

### APK release signé (optionnel)
Ajoutez 4 **secrets** (Settings → Secrets and variables → Actions → Secrets) : `RELEASE_KEYSTORE_BASE64` (`base64 -w0 release.jks`), `RELEASE_KEYSTORE_PASSWORD`, `RELEASE_KEY_ALIAS`, `RELEASE_KEY_PASSWORD`, puis choisissez `release` au lancement. Sans ces secrets, l’exécution release échoue volontairement. Ne commitez jamais de keystore.

Un seul artefact est publié : `CasaInvestRadar-APK`, contenant exactement `CasaInvestRadar-debug.apk` ou `CasaInvestRadar-release.apk` (jamais d’AAB ni de ZIP source).

Versions épinglées : JDK 17 (Temurin), Gradle 8.11.1 (wrapper inclus), Android Gradle Plugin 8.7.3, Kotlin 2.0.21, compileSdk/targetSdk 35, build-tools 35.0.0, minSdk 26.

---

## 2. État des fonctionnalités (implémenté / testé / configuré / indisponible)

| Fonctionnalité | Implémenté | Testé | Configuration requise / statut |
|---|---|---|---|
| Profil obligatoire, porte partagée API/moteur/worker | Oui | pytest (R03, APK03 côté serveur) | — |
| Vérification des affirmations (Confirmée / À confirmer / Sources contradictoires / Corrigée / retirée) | Oui | pytest N01–N09, R01, E01 | — |
| Scores court/long terme, portes bloquantes, classement | Oui | pytest S01–S05, R02, R04–R07 | Version `cir-regles-1.0.0` |
| Actualités (une carte par événement, liens groupés, résumé extractif seulement si accessible) | Oui | pytest N03, N06, N07, E02 | — |
| Worker (15/60 min, scan de clôture, reprises) | Oui | pytest E03 (sources simulées) | Doit tourner sur un hôte toujours allumé |
| Flux RSS approuvés | Oui | pytest (flux simulés) | **Non vérifié** sur un flux réel |
| Bourse de Casablanca / AMMC / Bank Al-Maghrib en automatique | Non (aucun accès documenté confirmé) | — | **Indisponible** : utiliser l’import manuel |
| Import manuel CSV + affirmations sourcées | Oui | pytest E04 | Compte administrateur (`ADMIN_EMAILS`) |
| OAuth X (lecture seule) | Oui (flux PKCE, jetons chiffrés) | Stockage/suppression testés ; flux réel **non vérifié** | `OAUTH_X_CLIENT_ID`, `TOKEN_ENCRYPTION_KEY`, accès API éventuellement payant |
| Facebook / Instagram / LinkedIn | Non | — | **Indisponible** dans cette version |
| Push FCM | Oui (optionnel) | **Non vérifié** | Variables `FCM_*` (APK) + `FCM_SERVICE_ACCOUNT_FILE` (serveur) |
| Paper trading | Oui | pytest R05, R08 | — |
| Application Android | Oui | Tests unitaires JVM (exécutés dans le workflow) | Compilation/installation à confirmer par votre exécution GitHub |

---

## 3. Architecture

```
android/                 Application Kotlin/Compose (Aujourd’hui, Fiche action, Actualités, Portefeuille, Alertes, Paramètres)
backend/app/domain/      Règles déterministes : profil, vérification, actualités, marché, scores, moteur, paper trading
backend/app/service.py   Orchestration PostgreSQL partagée par l’API et le worker
backend/app/main.py      API FastAPI (public : actualités, cours ; authentifié : profil, portefeuille, alertes)
backend/app/worker/      Worker indépendant (sondage des sources, réévaluation ciblée, envoi des alertes)
backend/migrations/      Migrations SQL PostgreSQL
backend/scoring_config   Règles versionnées (poids, barèmes, seuils, fraîcheur, calendrier)
scripts/validate_api_url.sh  Validation de API_BASE_URL (workflow)
.github/workflows/android-apk.yml  Le seul workflow
```

Le texte récupéré (articles, flux) est traité comme **donnée non fiable** : aucune instruction n’est exécutée, la vérification ne lit jamais le texte brut, le résumé est extractif (aucun chiffre inventé). Aucun LLM n’est requis.

---

## 4. Déployer l’API et le worker

Le worker doit tourner sur une machine **toujours allumée** : un worker local s’arrête quand votre ordinateur s’éteint. Si aucun worker n’est actif, l’application affiche « Surveillance automatique désactivée ».

**Option A — VPS avec Docker** (recommandé) :
```bash
cd backend
cp .env.example .env      # puis remplissez TOKEN_ENCRYPTION_KEY, ADMIN_EMAILS, HOSTED_MODE=true
export POSTGRES_PASSWORD='un-mot-de-passe-solide'
docker compose up -d --build
```
Placez un proxy HTTPS (Caddy/Nginx + certificat) devant le port 8000. L’application refuse HTTP.

**Option B — Render** : `backend/deploy/render.yaml` est un exemple de blueprint (API + worker + PostgreSQL), **non vérifié**.

**Variables** : voir `backend/.env.example`. `DATA_MODE=manuel|live|test` est affiché dans l’application (le mode `test` signale des données synthétiques).

---

## 5. Flux manuel sans abonnement (sans LLM, sans flux payant, sans réseau social)

Créez votre compte avec un e-mail listé dans `ADMIN_EMAILS`, puis :
```bash
API=https://<votre-api>
TOKEN=$(curl -s -X POST $API/v1/auth/register -H 'Content-Type: application/json' \
  -d '{"email":"vous@domaine.ma","password":"un-mot-de-passe"}' | python -c 'import sys,json;print(json.load(sys.stdin)["token"])')
H="Authorization: Bearer $TOKEN"

# 1) Valeurs (le MASI est la référence) et groupes de pairs
curl -X POST $API/v1/admin/instruments -H "$H" -H 'Content-Type: application/json' -d '[
 {"ticker":"MASI","name":"MASI","sector":"Indice"},
 {"ticker":"XYZ","name":"Société XYZ","sector":"Industrie","ir_domains":["xyz-groupe.ma"],"peer_group":"industrie"}]'

# 2) Cours et volumes (clôtures officielles) — CSV : ticker,date,close,volume,traded_value[,open][,kind][,observed_at]
curl -X POST "$API/v1/admin/prices/import?source_type=manuel" -H "$H" -H 'Content-Type: text/csv' --data-binary @cours.csv

# 3) Affirmation avec source, date ET passage ou page (une URL seule ne confirme jamais rien)
curl -X POST $API/v1/admin/claims -H "$H" -H 'Content-Type: application/json' -d '{
 "ticker":"XYZ","claim_type":"resultats","event_date":"2026-06-05",
 "fields":{"chiffre_affaires":{"period":"S1-2026","scope":"consolide"}},
 "evidence":[{"url":"https://www.xyz-groupe.ma/communiques/s1-2026.pdf","document_page":"p. 2",
   "passage":"Chiffre d’affaires consolidé S1 2026 : 1 200 MMAD","accessible":true,"published_at":"2026-06-05T09:00:00+00:00",
   "field_values":{"chiffre_affaires":{"value":1200,"unit":"MMAD","period":"S1-2026","scope":"consolide"}}}]}'

# 4) Analyse
curl -X POST $API/v1/admin/analysis/run -H "$H"
```
Fondamentaux long terme : `POST /v1/admin/fundamentals` (lien HTTPS vers le document obligatoire) et `POST /v1/admin/peer-groups` (au moins 5 pairs comparables, sinon « Non classé »). Opérations sur titres : `POST /v1/admin/corporate-actions`. Dans l’application, un administrateur peut aussi importer un CSV de cours depuis **Paramètres**.

---

## 6. Firebase (push optionnel)

L’APK par défaut se construit **sans** Firebase ; les alertes restent dans l’onglet Alertes.
1. Créez un projet Firebase et une application Android `ma.casainvestradar`.
2. Variables GitHub (pas des secrets) : `FCM_PROJECT_ID`, `FCM_APP_ID`, `FCM_API_KEY`, `FCM_SENDER_ID`.
3. Serveur : `FCM_SERVICE_ACCOUNT_FILE=/chemin/compte-service.json` (fichier hors dépôt).
4. Relancez le workflow. Paramètres affiche l’état Firebase, la permission Android et la configuration serveur. La livraison n’est pas garantie si le téléphone est hors ligne ou l’application arrêtée de force.

---

## 7. Tests

**Backend** (PostgreSQL requis, base isolée créée puis supprimée automatiquement) :
```bash
cd backend
python -m pip install -r requirements.txt
TEST_DATABASE_URL=postgresql://user:pass@localhost:5432/postgres python -m pytest -q -rA
```
Sans `TEST_DATABASE_URL`, les tests utilisent `pgserver` s’il est installé (`pip install pgserver`), sinon ils s’arrêtent (jamais comptés comme réussis). Horloge fixe (9 juin 2026, 17:00 Casablanca), sources simulées, données **synthétiques** étiquetées. Ces tests ne valident pas les connecteurs réels.

**Android** : `cd android && ./gradlew testDebugUnitTest`.

**Worker local** : `cd backend && DATABASE_URL=... python -m app.worker.run`.
**API locale** : `python -m app.db && uvicorn app.main:app --reload`.

---

## 8. Diagnostic

| Symptôme dans l’application | Cause probable | Action |
|---|---|---|
| « Serveur non configuré » | APK construit sans `API_BASE_URL` | Définir la variable puis relancer le workflow |
| Le workflow échoue à « Valider API_BASE_URL » | URL HTTP, locale, loopback ou d’exemple | Corriger la variable (HTTPS public) |
| « Serveur injoignable » / « Hors ligne · dernière synchronisation : … » | API arrêtée, DNS, certificat TLS invalide, pas de réseau | Tester `https://<api>/health` dans un navigateur ; vérifier le proxy HTTPS |
| « Surveillance automatique désactivée » | Aucun worker actif depuis 5 min | Démarrer le worker sur l’hôte toujours allumé |
| Bandeau « Réponses de TEST » | `DATA_MODE=test` sur le serveur | Passer en `manuel` ou `live` |
| « Complétez votre profil avant de voir des propositions » | Profil incomplet ou non confirmé | Paramètres → Mon profil investisseur → Confirmer |
| Aucune proposition, « Données insuffisantes » | Cours périmés, affirmations non confirmées, pairs insuffisants | Importer des données vérifiées |

---

## 9. Règles clés (version `cir-regles-1.0.0`)

- **Filtrer avant de classer** : profil, horizon, date de besoin des fonds, baisse réelle, preuves confirmées, fraîcheur, frais, budget, perte par position, perte modélisée du portefeuille, concentration sectorielle, liquidité (≥ 10× l’ordre, ≤ 4 séances sans échange sur 20), avantage net après frais, prix ≤ entrée maximale. Un score élevé ne contourne jamais une porte.
- **Dimensionnement fixe** : quantité entière = min(perte max par position ÷ perte nette par action au seuil, liquidités de l’horizon ÷ coût net par action) au prix d’entrée maximal. La liquidité ne réduit jamais l’ordre ; les limites portefeuille/secteur bloquent au lieu de réduire.
- **Fraîcheur** : clôture officielle valable si elle correspond à la dernière séance publiée (16:30, heure de Casablanca) ; intraday ≤ 20 min pendant la séance ; un cours antérieur à une information importante confirmée → « Réaction du marché non encore vérifiable ».
- **Frais** : connus → plan net possible ; estimés → « Idée provisoire » sans quantité ; inconnus → aucune proposition d’entrée. Glissement modélisé : 0,3 %.
- **Exemple synthétique** : catalyseur 100, +3 pts vs MASI, 65× de liquidité, ratio 2,4× → 30 + 18,75 + 15 + 18,75 = **82,50/100**.
- Le calendrier inclut les jours fériés à date fixe ; les fêtes religieuses doivent être ajoutées chaque année dans `holidays_extra_dates`.
