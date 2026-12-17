#!/bin/bash
# Copy one API key from this Mac to the live cloud app, without showing it.
#
#   bash scriptcraft-app-v3-container/set-cloud-key.sh ELEVENLABS_API_KEY
#
# The key is read from the 🔑 API Keys dialog's file (~/.scriptcraft/web_gui_settings.json), else from
# the repo's .env, and set as an environment variable on the Azure Container App. That makes a new
# revision of the live app (about a minute); later deploys keep it. Only the first 8 characters of the
# key's SHA-256 are printed, so the two copies can be compared.
#
# Run it yourself: it moves a credential, so it is not something the assistant runs for you.
set -euo pipefail

NAME="${1:-}"
case "$NAME" in
    ELEVENLABS_API_KEY) FIELD="elevenlabs_api_key" ;;
    TOPAZ_API_KEY)      FIELD="topaz_api_key" ;;
    MESHY_API_KEY)      FIELD="meshy_api_key" ;;
    *) echo "Usage: $0 ELEVENLABS_API_KEY | TOPAZ_API_KEY | MESHY_API_KEY"; exit 2 ;;
esac

HERE="$(cd "$(dirname "$0")" && pwd)"
RESOURCE_GROUP="scriptcraft-rg"
CONTAINER_APP_NAME="scriptcraft-app"
SETTINGS="$HOME/.scriptcraft/web_gui_settings.json"

VALUE=""
if [ -f "$SETTINGS" ]; then
    VALUE=$(python3 -c 'import json,sys; print((json.load(open(sys.argv[1])).get(sys.argv[2]) or "").strip())' "$SETTINGS" "$FIELD" 2>/dev/null || true)
fi
if [ -z "$VALUE" ] && [ -f "$HERE/../.env" ]; then
    VALUE=$(grep -E "^${NAME}=" "$HERE/../.env" | tail -1 | cut -d= -f2- | sed -e 's/^["'"'"']//' -e 's/["'"'"']$//' || true)
fi
if [ -z "$VALUE" ]; then
    echo "❌ $NAME was not found in the API Keys dialog's file or in .env on this Mac."
    exit 1
fi

HASH=$(printf '%s' "$VALUE" | shasum -a 256 | cut -c1-8)
echo "🔑 $NAME found on this Mac (sha256 ${HASH}…). Setting it on $CONTAINER_APP_NAME…"
az containerapp update --name "$CONTAINER_APP_NAME" --resource-group "$RESOURCE_GROUP" \
    --set-env-vars "$NAME=$VALUE" --output none

CLOUD=$(az containerapp show --name "$CONTAINER_APP_NAME" --resource-group "$RESOURCE_GROUP" \
    --query "properties.template.containers[0].env[?name=='$NAME'].value | [0]" -o tsv)
CLOUD_HASH=$(printf '%s' "$CLOUD" | shasum -a 256 | cut -c1-8)
REV=$(az containerapp show --name "$CONTAINER_APP_NAME" --resource-group "$RESOURCE_GROUP" \
    --query properties.latestRevisionName -o tsv)
if [ "$HASH" = "$CLOUD_HASH" ]; then
    echo "✅ The cloud app has the same key (sha256 ${CLOUD_HASH}…). New revision: $REV. Give it a minute, then reload the page."
else
    echo "❌ The cloud value does not match (sha256 ${CLOUD_HASH}…). Nothing else was changed."
    exit 1
fi
