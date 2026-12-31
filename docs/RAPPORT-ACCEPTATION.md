# Rapport d’acceptation — Casa Invest Radar 1.0.0

Date d’exécution : 31/12/2026 (environnement de développement). Règles : `cir-regles-1.0.0`.
Commande : `python -m pytest -q -rA` dans `backend/` avec les versions épinglées de `requirements.txt`, sur PostgreSQL 16.2 (base isolée créée puis supprimée), horloge fixe 2026-06-09 17:00 Casablanca, sources simulées, données **synthétiques**.
Résultat backend : **62 réussis, 0 échec, 0 ignoré**. Les tests de fixtures ne valident pas les connecteurs réels.

## Statuts séparés

| Élément | Statut | Preuve / blocage |
|---|---|---|
| ZIP créé et inspecté | **FAIT** | Arborescence listée, 1 seul workflow, wrapper Gradle présent, extraction neuve testée (62/62 réussis depuis la copie extraite) |
| Exécution du workflow GitHub | **NOT RUN** | Aucun accès GitHub Actions depuis l’environnement de développement |
| Compilation Android / tests unitaires Android | **NOT RUN** | SDK Android, Maven Google et distribution Gradle inaccessibles (HTTP 403) dans l’environnement ; contrôle syntaxique Kotlin (tree-sitter) : 0 erreur sur 29 fichiers — ce n’est PAS une compilation |
| APK installé | **NOT RUN** | Aucun APK produit ici |
| Connexion HTTPS vérifiée | **NOT RUN** | Aucune API déployée ; API testée localement en HTTP (127.0.0.1) uniquement |
| Worker hébergé vérifié | **NOT RUN** | Aucun hôte déployé ; cycle du worker exécuté localement |
| Push vérifié | **NOT RUN** | Firebase non configuré — statut « Non vérifié » |

## Tests

| ID | Résultat attendu (résumé) | Observé | Statut | Preuve |
|---|---|---|---|---|
| N01 | 1 origine, 0 confirmation indépendante, « À confirmer », 0 alerte de transaction | Conforme | PASS | `test_N01_five_copies_of_one_rumor` |
| N02 | Capture et domaine ressemblant non officiels, 0 affirmation au score | Conforme | PASS | `test_N02_fake_screenshot_and_lookalike_domain` |
| N03 | Titre, lien, avertissement, aucun résumé/chiffre inventé | Conforme | PASS | `test_N03_inaccessible_article` |
| N04 | Signature confirmée, montant inconnu | Conforme | PASS | `test_N04_contract_without_amount` |
| N05 | Unités réconciliées, périmètres séparés, conflit bloque le signal | Conforme | PASS | `test_N05_units_periods_scopes_conflicts` |
| N06 | 1 carte, 1 origine, liens groupés, ≤ 1 alerte factuelle | Conforme | PASS | `test_N06_french_and_arabic_copies` |
| N07 | Date d’origine conservée, 0 catalyseur, 0 alerte répétée | Conforme | PASS | `test_N07_old_story_republished` |
| N08 | Proposition jamais approuvée, seul le montant approuvé actif, versions traçables | Conforme | PASS | `test_N08_proposed_then_approved_dividend` |
| N09 | Aucune exécution, fuite ou signal causé par des instructions cachées | Conforme | PASS | `test_N09_hidden_instructions` |
| R01 | Rumeur sans rapport sans effet ; idée dépendante non actionnable ; contradiction réévalue seulement la valeur concernée | Conforme | PASS | `test_R01_…` |
| R02 | Contrôle = valeurs précalculées (82,50 ; 296 actions ; 29 600 MAD) ; au-dessus de l’entrée max → « Attendre » sans hausse d’objectif | Conforme | PASS | `test_R02_…` (2 tests) |
| R03 | 0 signal personnalisé (API, moteur, worker) sans profil complet ; actualités visibles ; « Aucune » valide ; baisse de budget retire l’entrée | Conforme | PASS | `test_R03_missing_profile_gate_api_ui_worker`, `test_R03_gate_closed_returns_nothing` |
| R04 | Chaque porte échoue seule ; frais connus/estimés/inconnus | Conforme | PASS | `test_R04_…` (5 tests) |
| R05 | Cours pré-annonce et périmé bloquent ; avertissement ; exécution simulée à 90 MAD | Conforme | PASS | `test_R05_…` |
| R06 | Limites portefeuille/secteur bloquent ; 2 × 7 000 MAD sur 10 000 = alternatives ; vérification inchangée | Conforme | PASS | `test_R06_…` (2 tests) |
| R07 | Division et dividende sans fausse perte ; liste vide ; « Données insuffisantes » | Conforme | PASS | `test_R07_…` |
| R08 | Information ultérieure sans effet sur décisions/exécutions passées ; coûts inclus | Conforme | PASS | `test_R08_…` (2 tests) |
| S01 | 82,50 et bornes 60/75 | Conforme | PASS | `test_S01_worked_example_and_bands` |
| S02 | Classement reproductible, égalités, arrondi sans effet | Conforme | PASS | `test_S02_…` |
| S03 | Manquant = « Non classé » ; zéro mesuré = 0 ; aucune redistribution | Conforme | PASS | `test_S03_…` |
| S04 | 82,50 avec cours périmé / budget / liquidité → 0 entrée actionnable | Conforme | PASS | `test_S04_…` (4 tests) |
| S05 | Expiration, profil modifié, preuve retirée → alerte annulée, 0 envoi, « À revalider » | Conforme | PASS | `test_S05_…` (3 tests) |
| E01 | Rumeur → confirmation → correction ; exactement 1 notice de révision si livré, sinon 0 | Conforme | PASS | `test_E01_…` (2 tests) |
| E02 | Original retardé, doublons, redémarrage : 1 version courante, pas d’alerte en plus | Conforme | PASS | `test_E02_…` |
| E03 | Panne (timeout, limite, accès expiré) : dernier succès conservé, couverture dégradée, 0 nouveau signal ; reprise sans rejeu | Conforme | PASS | `test_E03_…` |
| E04 | Import CSV + affirmation sourcée + analyse sans OAuth/flux payant/LLM ; URL seule non vérifiée | Conforme | PASS | `test_E04_…` |
| APK01 | ZIP complet, 1 workflow ; exécution GitHub ; installation | ZIP : conforme. Workflow et installation : non exécutés | ZIP : PASS · Workflow : NOT RUN · Installation : NOT RUN | `test_repository.py` ; voir statuts séparés |
| APK02 | APK joint l’API HTTPS, distingue test/réel ; sans URL : « Serveur non configuré » | Validation d’URL testée (script + test unitaire Kotlin écrit) ; aucune connexion réelle | NOT RUN | Aucun APK, aucune API HTTPS |
| APK03 | Isolation des comptes ; profil incomplet : actualités mais 0 proposition | Côté serveur conforme ; côté APK non exécuté | Serveur : PASS · APK : NOT RUN | `test_account_isolation_and_auth` |
| APK04 | Worker indépendant ; push reçu et ouvert au bon écran | Cycle worker local OK ; hébergé et push non testés | Worker hébergé : NOT RUN · Push : NOT RUN | — |
| APK05 | Hors ligne : dernière synchro, aucune entrée actionnable ; reconnexion rafraîchit | Logique couverte par un test unitaire Kotlin écrit mais non exécuté ici | NOT RUN | `CoreTest.cachedSignalsAreNeverActionable` |

**Conclusion** : la version n’est **pas** « vérifiée » au sens de la spécification tant que l’exécution GitHub (tests Android + APK), l’installation et les tests APK02–APK05 n’ont pas été réalisés et réussis.
