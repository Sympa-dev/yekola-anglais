# Ye Kola-Anglais — Backend API (Phase 1 : Fondation)

Backend modulaire professionnel développé avec **Python 3.13**, **FastAPI**, **Pydantic v2**, **SQLAlchemy 2**, **Alembic**, **Supabase (Auth JWT & PostgreSQL + RLS)** et **Redis** (stockage **Cloudflare R2** prévu en Phase 2).

## État des phases

- **Phase 1 — Fondation** : ✅ Implémentée et testée localement (SQLite pour tests unitaires/intégration ; prêt pour PostgreSQL/Supabase).
  - Architecture modulaire par domaines (`identity`, `users`, `roles`, `audit`).
  - Configuration typée via Pydantic Settings v2 (`.env.example`).
  - Vérification stricte des JWT Supabase Auth (`RS256`/`ES256` via JWKS ou `HS256` legacy optionnel) : signature, expiration, émetteur (`iss`), audience (`aud`), `sub`.
  - Synchronisation JIT du profil applicatif (`profiles`) lié à `auth.users(id)`.
  - RBAC multi-rôles (10 rôles) et permissions granulaires, protection anti-escalade de privilèges (`ADMIN` ne peut pas attribuer `ADMIN` ni `SUPER_ADMIN`).
  - Historique de connexion (`login_history`) et journal d'audit immuable (`audit_logs`) avec masquage automatique des clés sensibles.
  - Migration Alembic initiale (`20261225_0001_phase1_identity_rbac_audit.py`).
  - Script SQL Supabase (`scripts/supabase_rls_phase1.sql`) : FK `auth.users(id)`, trigger, RLS sur toutes les tables Phase 1.
  - Observabilité : logs JSON structurés, `X-Request-ID`, `X-Correlation-ID`, `X-Response-Time-Ms`, `/health`, `/ready`.
- **Academy** : modèles, routes cours/apprentissage et import PDF présents; garde d'accès enseignant, réponses quiz, uploads et traitement asynchrone PDF renforcés.
- **Library & Marketplace** : catalogues, modération des ressources et produits, vendeurs, panier, aperçu de commande et commandes en attente.
- **Practice & Certification** : flashcards, banque d'exercices, examens et vérification/révocation des certificats implémentés; migration `20261225_0005` à appliquer dans l'environnement déployé.
- **Domaines suivants** : prestataire de paiement/webhooks, AI Tutor, Institutions, Admin, retraits/commissions et blog/contact restent à livrer progressivement.

## Architecture Phase 1

```text
backend/
├── app/
│   ├── main.py
│   ├── core/               # config, security (JWT), permissions, exceptions, logging, middleware
│   ├── api/v1/router.py    # agrégation des routes /api/v1
│   ├── modules/
│   │   ├── identity/       # /auth/me, /auth/session, /auth/logout-event, dépendances RBAC
│   │   ├── users/          # /users/me, /users/me/login-history, /users/{id}, /users/{id}/status
│   │   ├── roles/          # /roles, /permissions, /users/{id}/roles
│   │   └── audit/          # /audit-logs
│   ├── infrastructure/     # database, supabase (JWKS), cache (Redis)
│   └── shared/             # enums, schemas, utils
├── migrations/             # Alembic
├── scripts/
│   ├── seed_rbac.py
│   └── supabase_rls_phase1.sql
└── tests/                  # Pytest (RS256 réel, RBAC, ownership, audit, observabilité)
```

## Démarrage local

```bash
cp .env.example .env
# Renseignez au minimum SUPABASE_URL, SUPABASE_JWT_JWKS_URL et SUPABASE_DB_URL

# Migrations & seed RBAC
alembic upgrade head
python -m scripts.seed_rbac

# Sur Supabase PostgreSQL, exécutez ensuite scripts/supabase_rls_phase1.sql dans le SQL Editor

# Lancer l'API
uvicorn app.main:app --reload --port 8000
```

`CORS_ORIGINS=["*"]` autorise toutes les origines navigateur et désactive les credentials CORS (cookies). Le client doit utiliser l'en-tête Bearer; en production, une allowlist des domaines réels reste préférable. Définissez la même variable dans l'environnement du déploiement, puis redémarrez ou reconstruisez l'API.

## Avec Docker Compose (dev local)

```bash
# Appliquer les migrations avant le premier démarrage
docker compose run --rm api alembic upgrade head

# Démarre l'API, PostgreSQL, Redis et le worker PDF Celery
PDF_IMPORT_ASYNC_ENABLED=true docker compose up --build
```

### Import PDF Academy

L'API enregistre d'abord le job et le fichier dans le stockage privé. Avec `PDF_IMPORT_ASYNC_ENABLED=true`, elle envoie uniquement l'identifiant du job à Celery et répond `202 Accepted`; le worker télécharge le PDF privé, traite le job et le fait passer de `queued` à `processing`, puis `completed` ou `failed`. Les livraisons concurrentes sont ignorées et un job `processing` sans activité est récupérable après `PDF_IMPORT_STALE_AFTER_SECONDS` (30 minutes par défaut). Consultez `GET /api/v1/admin/courses/import-jobs/{jobId}` pour le résultat.

Dans un lancement local sans broker, laissez `PDF_IMPORT_ASYNC_ENABLED=false` : l'API traite le fichier de façon synchrone et renvoie le job terminé. Pour exécuter le worker hors Compose, installez l'extra `worker`, configurez `REDIS_URL` et lancez `celery -A app.workers.celery_app:celery_app worker --loglevel=INFO`. Le worker et l'API doivent partager la même base PostgreSQL, le même Redis, le bucket de stockage privé et la configuration Supabase Storage.

### E-mails transactionnels

Le worker Celery partagé accepte aussi la tâche `app.workers.email_tasks.send_email` pour l'envoi SMTP asynchrone, avec texte brut et HTML facultatif. Configurez `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_USE_TLS` ou `SMTP_USE_SSL`, `SMTP_TIMEOUT_SECONDS` et `EMAIL_FROM`. Les erreurs réseau/SMTP transitoires sont réessayées jusqu'à cinq fois avec backoff; une configuration ou adresse invalide échoue sans retry. Utilisez `dispatch_email(...)` pour l'enqueue depuis le backend. Cela ne remplace pas les e-mails de confirmation d'inscription, qui restent gérés par Supabase Auth.

### Library, Marketplace & commandes

Les routes de catalogue sont sous `/api/v1` : `GET /library/resources`, `GET /library/resources/{id}`, `GET /marketplace/products`, `GET /marketplace/products/{id}` et `GET /marketplace/sellers/{sellerId}`. Les utilisateurs `AUTHOR`/`PUBLISHER` peuvent soumettre une ressource; `SELLER`/`AUTHOR`/`PUBLISHER` peuvent soumettre un produit. Les nouvelles soumissions restent `pending` jusqu'à leur modération par un administrateur (`PATCH /admin/library/resources/{id}/status` et `PATCH /admin/products/{id}/status`). Les éléments non publiés ne sont visibles qu'à leur propriétaire et aux administrateurs.

Les endpoints authentifiés `GET /cart`, `POST /cart/items`, `PATCH /cart/items/{id}`, `DELETE /cart/items/{id}`, `POST /orders/preview`, `POST /orders/checkout` et `GET /orders/my` gèrent le panier et les commandes. Les prix et réductions sont calculés côté serveur. Les commandes créées par checkout ont le statut `pending` : elles ne créent ni inscription Academy ni `UserEntitlement`, et ne donnent aucun accès payant. Les URLs de téléchargement Library sont signées pour 15 minutes; les ressources gratuites sont accessibles sans achat, les ressources payantes exigent un entitlement ou un rôle administrateur.

Le code promotionnel initial `YEKOLA10` applique 10 %; le taux de commission initial est de 15 % et est enregistré sur chaque ligne de commande. Les commandes en attente ne consomment pas le quota d'un code promo. Aucun prestataire de paiement n'est encore intégré : la confirmation de paiement, la consommation définitive des quotas promo et l'octroi d'accès doivent être ajoutés dans un flux futur de webhooks vérifiés et idempotents.

### Practice & Certification

`GET /api/v1/practice/flashcards` et `GET /api/v1/practice/questions` exposent uniquement le contenu publié; les questions publiques ne contiennent ni réponse correcte ni explication. Les tentatives authentifiées (`POST /api/v1/practice/attempts`) sont notées côté serveur et enregistrées. Les administrateurs créent les flashcards/questions via `/api/v1/practice/admin/*`.

Les certifications se créent en brouillon via `POST /api/v1/certifications/admin/programs`, leurs questions sont remplacées via `PUT /api/v1/certifications/admin/programs/{id}/questions`, puis publiées via `PATCH /api/v1/certifications/admin/programs/{id}/status`. Les examens publics n'exposent jamais les réponses; `POST /api/v1/certifications/{id}/attempts` applique le seuil et la limite de tentatives côté serveur. Une réussite génère un numéro séquentiel `YKA-YYYY-NNNNNN`. `GET /api/v1/certifications/verify/{certificateNumber}` retourne `valid`, `revoked` ou `not_found` sans exposer l'e-mail du titulaire. Les administrateurs peuvent révoquer/rétablir un certificat via `PATCH /api/v1/certifications/admin/certificates/{id}/status?revoked=true|false`; ces actions sont auditées.

Après déploiement, appliquer les migrations avec `alembic upgrade head`. La réponse `/ready` dépend toujours de la configuration réelle de PostgreSQL, Supabase Auth et Redis; CORS doit aussi être réglé dans les variables du fournisseur de déploiement, indépendamment des valeurs locales.

## Exécuter les tests

```bash
pytest
```

## Note critique sur Supabase RLS & rôles de connexion

Les politiques RLS définies dans `scripts/supabase_rls_phase1.sql` protègent les accès directs PostgREST (`anon` / `authenticated`).
Lorsque FastAPI se connecte à PostgreSQL avec un rôle privilégié (`postgres` ou `service_role`), **PostgreSQL contourne RLS**. C'est pourquoi FastAPI applique explicitement toutes les règles RBAC et de propriété dans les dépendances et services de chaque module.

## Endpoints Phase 1 (Contrat Angular 22)

Toutes les réponses suivent l'enveloppe standard `{ "data": ..., "meta": { "request_id", "timestamp" } }` (ou `{ "items", "pagination", "meta" }` pour la pagination), et les erreurs `{ "error": { "code", "message", "details", "request_id" } }`.

| Méthode | Endpoint | Auth / Permission |
|---|---|---|
| `GET` | `/health` | Public |
| `GET` | `/ready` | Public (statut réel des dépendances) |
| `GET` | `/api/v1/auth/me` | Bearer Supabase JWT |
| `POST` | `/api/v1/auth/complete-registration` | Bearer Supabase JWT (compléter le profil après signup Supabase) |
| `GET` | `/api/v1/auth/session` | Bearer Supabase JWT |
| `POST` | `/api/v1/auth/logout-event` | Bearer Supabase JWT |
| `GET` | `/api/v1/users/me` | Bearer Supabase JWT |
| `PATCH` | `/api/v1/users/me` | Bearer Supabase JWT (champs non sensibles uniquement) |
| `GET` | `/api/v1/users/me/login-history` | Bearer Supabase JWT |
| `GET` | `/api/v1/users/{user_id}` | Permission `profile:read_any` |
| `PATCH` | `/api/v1/users/{user_id}/status` | Permission `profile:update_any` |
| `GET` | `/api/v1/roles` | Permission `role:read` |
| `GET` | `/api/v1/permissions` | Permission `role:read` |
| `GET` | `/api/v1/users/{user_id}/roles` | Permission `role:read` |
| `POST` | `/api/v1/users/{user_id}/roles` | Permission `role:assign` (`SUPER_ADMIN` requis pour `ADMIN`/`SUPER_ADMIN`) |
| `DELETE` | `/api/v1/users/{user_id}/roles/{role_code}` | Permission `role:assign` (`SUPER_ADMIN` requis pour `ADMIN`/`SUPER_ADMIN`) |
| `GET` | `/api/v1/audit-logs` | Permission `audit:read` |

L'inscription email/mot de passe est effectuée par le client Supabase Auth, qui gère aussi la confirmation email. Après obtention d'un JWT, le client appelle `POST /api/v1/auth/complete-registration` avec `firstName` et `lastName` obligatoires; les autres champs de profil sont facultatifs. Le backend lie le profil au `sub` signé du JWT, attribue uniquement le rôle par défaut `LEARNER`, et refuse les champs comme `email`, `password`, `role` ou `accountStatus`. Aucun mot de passe n'est reçu ou stocké par l'API.

# yekola-anglais
