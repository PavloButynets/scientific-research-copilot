#!/usr/bin/env bash
set -euo pipefail

deploy_dir=${DEPLOY_DIR:-/home/ubuntu/scientific-research-copilot}
compose_file="$deploy_dir/docker-compose.production.yml"
env_file="$deploy_dir/.env.production"
nginx_container=${NGINX_CONTAINER:-entropytunnel-ui-1}

cd "$deploy_dir"
test -f "$env_file"
chmod 600 "$env_file"

previous_nginx="$deploy_dir/releases/previous/infra/nginx/research.conf"
nginx_changed=true
if test -f "$previous_nginx" && cmp -s "$previous_nginx" "$deploy_dir/infra/nginx/research.conf"; then
  nginx_changed=false
fi

if "$nginx_changed"; then
  if ! docker exec "$nginx_container" nginx -t; then
    if test -f "$previous_nginx"; then
      cp "$previous_nginx" "$deploy_dir/infra/nginx/research.conf"
      docker exec "$nginx_container" nginx -t
    fi
    exit 1
  fi
fi

docker compose --env-file "$env_file" -f "$compose_file" config -q
docker compose --env-file "$env_file" -f "$compose_file" up -d --build

if ! docker network inspect research-copilot-edge --format '{{range .Containers}}{{println .Name}}{{end}}' | grep -qx "$nginx_container"; then
  docker network connect research-copilot-edge "$nginx_container"
fi

if "$nginx_changed"; then
  docker exec "$nginx_container" nginx -t
  docker exec "$nginx_container" nginx -s reload
fi

curl --fail --silent --show-error --retry 12 --retry-delay 5 https://research.entropy-tunnel.xyz/health >/dev/null
curl --fail --silent --show-error --retry 12 --retry-delay 5 https://research.entropy-tunnel.xyz/ready >/dev/null
