#!/usr/bin/env bash
# Valide API_BASE_URL (format uniquement — la joignabilité du serveur n'est PAS vérifiée).
# Vide : APK de test sans connexion (« Serveur non configuré »). Invalide : échec.
set -euo pipefail
url="${1-}"
url="$(printf '%s' "$url" | tr -d '[:space:]')"
url="${url%/}"
out="${GITHUB_ENV:-/dev/null}"
if [ -z "$url" ]; then
  echo "API_BASE_URL non définie : APK installable sans connexion, état « Serveur non configuré » (aucune donnée de démonstration)."
  echo "API_BASE_URL=" >> "$out"
  exit 0
fi
fail() { echo "::error::API_BASE_URL refusée : $1"; exit 1; }
case "$url" in https://*) ;; *) fail "HTTPS obligatoire" ;; esac
if printf '%s' "$url" | grep -Eiq '^https://(localhost|127\.|0\.0\.0\.0|\[::1\]|10\.0\.2\.2)'; then fail "adresse locale ou loopback"; fi
if printf '%s' "$url" | grep -Eiq '(example\.(com|org|net)|your[-_]?(api|server|domain)|changeme|placeholder|<|>|xxx)'; then fail "valeur d'exemple"; fi
echo "API_BASE_URL acceptée (format) : $url — une URL configurée ne prouve pas que l'API est joignable."
echo "API_BASE_URL=$url" >> "$out"
