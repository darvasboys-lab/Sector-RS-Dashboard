#!/usr/bin/env bash
# Run once from the owner's own trusted laptop. Never use a shared terminal.
set -euo pipefail
set +x
umask 077
R=darvasboys-lab/Sector-RS-Dashboard
E=trinity-pocket-release
B=trinity-pocket-release
D="$HOME/.trinity-pocket-signing"
for cmd in gh keytool openssl; do
  command -v "$cmd" >/dev/null || { echo "Install $cmd first."; exit 1; }
done
[[ "$(gh api user --jq .login)" == darvasboys-lab ]] || { echo "Sign in with gh auth login as darvasboys-lab."; exit 1; }
[[ "$(gh repo view "$R" --json viewerPermission --jq .viewerPermission)" == ADMIN ]] || { echo "Repository admin required."; exit 1; }
envs=$(gh api --paginate "repos/$R/environments" --jq '.environments[].name')
if ! printf '%s\n' "$envs" | grep -Fxq "$E"; then
  printf '%s' '{"deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}' |
    gh api --method PUT "repos/$R/environments/$E" --input - >/dev/null
fi
[[ "$(gh api "repos/$R/environments/$E" --jq '.deployment_branch_policy | (.custom_branch_policies and (.protected_branches|not))')" == true ]] || {
  echo "Existing environment policy is not restricted; inspect it manually."; exit 1;
}
policies=$(gh api --paginate "repos/$R/environments/$E/deployment-branch-policies" --jq '.branch_policies[] | [.type,.name] | join(":")')
if [[ -z "$policies" ]]; then
  gh api --method POST "repos/$R/environments/$E/deployment-branch-policies" -f name="$B" -f type=branch >/dev/null
fi
[[ "$(gh api --paginate "repos/$R/environments/$E/deployment-branch-policies" --jq '.branch_policies[] | [.type,.name] | join(":")')" == "branch:$B" ]] || {
  echo "Unexpected environment branch policies; stop."; exit 1;
}
secrets=$(gh api --paginate "repos/$R/environments/$E/secrets" --jq '.secrets[].name')
variables=$(gh api --paginate "repos/$R/environments/$E/variables" --jq '.variables[].name')
if printf '%s\n' "$secrets" | grep -Eq '^POCKET_KEYSTORE_(B64|PASSWORD)$' ||
   printf '%s\n' "$variables" | grep -Fxq POCKET_CERT_SHA256; then
  echo "Existing signing configuration detected. Do not overwrite it. Ask to verify it."
  exit 1
fi
mkdir -p "$D"
chmod 700 "$D"
if [[ ! -e "$D/trinity-pocket.p12" && ! -e "$D/password" ]]; then
  openssl rand -hex 32 | tr -d '\n' > "$D/password"
  export STORE_PASSWORD="$(cat "$D/password")"
  keytool -genkeypair -storetype PKCS12 -keystore "$D/trinity-pocket.p12" -alias trinity-pocket -keyalg RSA -keysize 3072 -validity 36500 -dname 'CN=Trinity Pocket, O=Trinity Momentum' -storepass:env STORE_PASSWORD -keypass:env STORE_PASSWORD
fi
[[ -s "$D/trinity-pocket.p12" && -s "$D/password" ]] || { echo "Incomplete local backup; do not generate a new key."; exit 1; }
export STORE_PASSWORD="$(cat "$D/password")"
CERT=$(keytool -exportcert -alias trinity-pocket -keystore "$D/trinity-pocket.p12" -storepass:env STORE_PASSWORD | openssl dgst -sha256 | awk '{print $NF}')
[[ "$CERT" =~ ^[0-9a-f]{64}$ ]]
openssl base64 -A -in "$D/trinity-pocket.p12" | gh secret set POCKET_KEYSTORE_B64 --repo "$R" --env "$E"
printf '%s' "$STORE_PASSWORD" | gh secret set POCKET_KEYSTORE_PASSWORD --repo "$R" --env "$E"
gh variable set POCKET_CERT_SHA256 --repo "$R" --env "$E" --body "$CERT"
unset STORE_PASSWORD
echo "Permanent signing configured. Backup is in $D (keep private and securely backed up)."
echo "Public certificate SHA-256: $CERT"
echo "Tell ChatGPT: signing setup done. Do not share the keystore or password."
