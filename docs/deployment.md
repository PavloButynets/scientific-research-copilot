# Production deployment

The complete application runs on `entropy-tunnel`: production Next.js, FastAPI,
Dramatiq, PostgreSQL/pgvector, and Redis. The existing EntropyTunnel nginx owns
ports 80/443 and routes the exact host `research.entropy-tunnel.xyz` to the web
and API containers over `research-copilot-edge`. PostgreSQL and Redis have no
published ports.

## One-time server setup

```bash
cp .env.production.example .env.production
# Replace POSTGRES_PASSWORD with a random value; keep mode 600.
docker compose --env-file .env.production -f docker-compose.production.yml up -d --build
docker network connect research-copilot-edge entropytunnel-ui-1
```

After making timestamped backups of the existing EntropyTunnel compose and nginx
files, apply the checked-in non-destructive override:

```bash
docker compose \
  -f /home/ubuntu/EntropyTunnel/docker-compose.yml \
  -f infra/nginx/docker-compose.entropytunnel.yml \
  config -q
docker compose \
  -f /home/ubuntu/EntropyTunnel/docker-compose.yml \
  -f infra/nginx/docker-compose.entropytunnel.yml \
  up -d --no-deps ui
```

Validate with `nginx -t` before every reload or recreation.

## CI/CD

`.github/workflows/deploy.yml` validates pull requests, but deploys only pushes
to `main`. Configure these GitHub Actions secrets:

- `DEPLOY_SSH_HOST`: SSH host name or IP.
- `DEPLOY_SSH_USER`: `ubuntu` on the current host.
- `DEPLOY_SSH_PRIVATE_KEY`: private deploy key; install its public half in the
  server user's `authorized_keys`.
- `DEPLOY_SSH_KNOWN_HOSTS`: pinned `ssh-keyscan` output verified out of band.

The real `.env.production` stays only on the server. Deploys are serialized,
back up the previous source/config, never remove named volumes, validate Compose
and nginx, and smoke-test health/readiness.

## Rollback

Restore a timestamped deployment backup, then run:

```bash
docker compose --env-file .env.production -f docker-compose.production.yml up -d --build
docker exec entropytunnel-ui-1 nginx -t
docker exec entropytunnel-ui-1 nginx -s reload
```

Do not run `down -v`: named volumes hold PostgreSQL, Redis, PDFs, and the Hugging
Face cache. To undo the one-time nginx integration, restore the timestamped
EntropyTunnel compose/nginx backups and recreate only its `ui` service.

## Security boundary

Set `APP_PASSWORD` in `.env.production`. With it set, every route except `/health`,
`/ready` and `/api/v1/auth/{status,login,logout}` (including `/docs` and
`/openapi.json`) answers 401 without a valid session cookie. `POST /api/v1/auth/login`
checks the password and sets `rc_session`: an HttpOnly, `Secure`, `SameSite=Lax`
cookie holding an expiry timestamp signed with HMAC-SHA256, valid for
`AUTH_SESSION_DAYS` (default 30). The signing key is derived from the password, so
changing `APP_PASSWORD` and restarting `api` signs everyone out. nginx limits login
attempts to 5 per minute per IP.

This is a single shared password, not per-user accounts: everyone who knows it sees
the same library and history. CORS stays restricted to the production origin.
