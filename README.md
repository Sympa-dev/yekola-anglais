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
- **Phases 2 à 11** : Planifiées (Cloudflare R2, Academy, Library, Marketplace, Finance/Ledger, Certification, Practice/AI Tutor, Institutions, Admin, Hardening).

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

## Avec Docker Compose (dev local)

```bash
docker compose up --build
```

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

# yekola-anglais
