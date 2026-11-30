#!/bin/bash

set -euo pipefail

if [ "${DEBUG_LEVEL:-0}" -gt 0 ]; then
  set -x
fi

echo "Checking GitHub App integration..."

# Validate required variables
required_vars=(
  CERTORA_LOG_DIR
  GROUP_ID
  CERTORA_API_SUBDOMAIN
  ACTIONS_ID_TOKEN_REQUEST_TOKEN
  ACTIONS_ID_TOKEN_REQUEST_URL
  GITHUB_EVENT_PATH
  CERTORA_CONFIGURATIONS_HASH
  CERTORA_REPLACE_COMMENTS
  CERTORA_JOB_NAME
  CERTORA_GH_REVIEW
  CERTORA_GH_REVIEW_JOBS
  CERTORA_AUTO_RERUN_TIMEOUTS
  CERTORA_STABLE_STATUS_NAME
  COMMIT_SHA
)

missing_args=false

for var in "${required_vars[@]}"; do
  if [ -z "${!var:-}" ]; then
    echo "::error title=Missing variable::$var is required but not set"
    missing_args=true
  fi
done

if [ "$missing_args" = true ]; then
  exit 1
fi

GHINT_LOG="$CERTORA_LOG_DIR/gh-int.json"

CERT_GH_APP_LINK='https://github.com/apps/certora-run'
CERT_GH_ACTION_LINK='https://github.com/Certora/certora-run-action'

# Fetch OIDC token
TOKEN="$(curl -sSfL --retry 3 --max-time 30 -G --data-urlencode "audience=https://$CERTORA_API_SUBDOMAIN.certora.com/ci/github" -H "Authorization: bearer $ACTIONS_ID_TOKEN_REQUEST_TOKEN" "$ACTIONS_ID_TOKEN_REQUEST_URL" | jq -r .value)"
if [ -z "$TOKEN" ] || [ "$TOKEN" = "null" ]; then
  echo "::error title=Token Retrieval Failed::Could not fetch GitHub OIDC token."
  exit 1
fi

# Resolved per-event by action.yml's "Fetch Relevant Commit SHA" step, which knows the
# payload shape, and handed off under a CERTORA_-prefixed name so it doesn't collide with
# a consumer's own PR_NUMBER in $GITHUB_ENV. The fallback keeps this script usable
# standalone; `.issue.number` covers issue_comment, where `.pull_request.number` does not
# exist.
if [ -z "${CERTORA_PR_NUMBER:-}" ]; then
  PR_NUMBER="$(jq --raw-output '.pull_request.number // .issue.number // empty' "$GITHUB_EVENT_PATH")"
else
  PR_NUMBER="$CERTORA_PR_NUMBER"
fi

ERROR_MSG="Please install the Certora GitHub App ($CERT_GH_APP_LINK) and follow the guide from Certora GitHub Action ($CERT_GH_ACTION_LINK)."

# JSON payload
PAYLOAD=$(jq -n \
  --arg group_id "$GROUP_ID" \
  --arg commit "$COMMIT_SHA" \
  --arg action_ref "$CERTORA_ACTION_REF" \
  --arg config_hash "$CERTORA_CONFIGURATIONS_HASH" \
  --argjson replace_comments "$CERTORA_REPLACE_COMMENTS" \
  --argjson pr_number "${PR_NUMBER:-null}" \
  --arg job_name "$CERTORA_JOB_NAME" \
  --arg gh_review "$CERTORA_GH_REVIEW" \
  --arg gh_review_jobs "$CERTORA_GH_REVIEW_JOBS" \
  --argjson auto_rerun_timeouts "$CERTORA_AUTO_RERUN_TIMEOUTS" \
  --argjson stable_status_name "$CERTORA_STABLE_STATUS_NAME" \
  '{group_id: $group_id, commit: $commit, action_ref: $action_ref, config_hash: $config_hash, replace_comments: $replace_comments, pr_number: $pr_number, job_name: $job_name, gh_review: $gh_review, gh_review_jobs: $gh_review_jobs, auto_rerun_timeouts: $auto_rerun_timeouts, stable_status_name: $stable_status_name}')

# Make API request to verify GitHub App integration
curl -sSL --proto '=https' --tlsv1.2 --retry 10 --max-time 60 --retry-connrefused --fail-with-body -X POST "https://$CERTORA_API_SUBDOMAIN.certora.com/v1/github-app/verify" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d "$PAYLOAD" >"$GHINT_LOG" || {
  echo "::error title=Certora GitHub Application Integration Missing::$(jq -r '"Error \(.status_code): \(.detail)"' "$GHINT_LOG") - $ERROR_MSG"
  cat "$GHINT_LOG"
  exit 1
}
