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

Add this read-only bind mount to the existing EntropyTunnel `ui` service, after
making timestamped backups of its compose and nginx files:

```yaml
volumes:
  - /etc/letsencrypt:/etc/letsencrypt:ro
  - /home/ubuntu/scientific-research-copilot/infra/nginx/research.conf:/etc/nginx/conf.d/research.conf:ro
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

CORS is restricted to the same production origin, but CORS is not authentication.
Until authentication is added, anyone can call the public API, create records,
and consume resources within nginx rate limits. Do not add paid LLM credentials
unless that exposure is acceptable.
