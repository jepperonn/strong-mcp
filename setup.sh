#!/bin/sh
# Fly.io fallback deploy for strong-mcp (Manufact is the preferred host).
# Set the secrets first:
#   fly secrets set PUBLIC_URL=https://<app>.fly.dev MCP_PASSCODE=<passcode>
# Then run: ./setup.sh
set -e
cd "$(dirname "$0")"
fly deploy
