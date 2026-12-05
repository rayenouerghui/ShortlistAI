#!/usr/bin/env bash
# Runs on the app server. Usage: deploy.sh <image-tag>
set -euo pipefail
cd /opt/shortlistai

NEW_TAG="$1"
PREV_TAG=""
[ -f .current_tag ] && PREV_TAG="$(cat .current_tag)"

healthy() {
  for _ in $(seq 1 40); do
    if curl -fsS -m 3 http://127.0.0.1/api/health >/dev/null 2>&1; then
      return 0
    fi
    sleep 3
  done
  return 1
}

deploy() {
  export TAG="$1"
  docker compose pull app || return 1
  docker compose up -d --no-build --remove-orphans || true
  healthy
}

echo "Previous tag: ${PREV_TAG:-none} / New tag: $NEW_TAG"

if deploy "$NEW_TAG"; then
  echo "$NEW_TAG" > .current_tag
  docker image prune -f >/dev/null
  echo "DEPLOY OK: $NEW_TAG"
  exit 0
fi

echo "DEPLOY FAILED: $NEW_TAG did not become healthy"
docker compose logs --tail=30 app || true

if [ -n "$PREV_TAG" ]; then
  echo "ROLLING BACK to $PREV_TAG"
  if deploy "$PREV_TAG"; then
    echo "ROLLBACK OK: running $PREV_TAG"
  else
    echo "ROLLBACK FAILED: manual intervention needed"
  fi
fi
exit 1
