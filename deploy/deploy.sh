#!/usr/bin/env bash
# Deploy the API and UI to Cloud Run with Gemini on Vertex AI.
# Usage: PROJECT_ID=my-proj REGION=us-central1 ./deploy/deploy.sh
set -euo pipefail
: "${PROJECT_ID:?set PROJECT_ID}"
REGION="${REGION:-us-central1}"
REPO=paynest
IMAGE="$REGION-docker.pkg.dev/$PROJECT_ID/$REPO/support-agents:$(git rev-parse --short HEAD 2>/dev/null || date +%s)"
SA="paynest-agents@$PROJECT_ID.iam.gserviceaccount.com"

gcloud config set project "$PROJECT_ID"
gcloud services enable run.googleapis.com aiplatform.googleapis.com artifactregistry.googleapis.com \
  cloudbuild.googleapis.com secretmanager.googleapis.com

# Runtime identity: only what it needs (Vertex AI calls + reading its one secret). No key files.
gcloud iam service-accounts describe "$SA" >/dev/null 2>&1 || \
  gcloud iam service-accounts create paynest-agents --display-name "PayNest support agents"
gcloud projects add-iam-policy-binding "$PROJECT_ID" --member "serviceAccount:$SA" --role roles/aiplatform.user >/dev/null

# API key shared by UI -> API, stored in Secret Manager (generated here, never written to the repo).
if ! gcloud secrets describe paynest-api-key >/dev/null 2>&1; then
  openssl rand -hex 24 | tr -d '\n' | gcloud secrets create paynest-api-key --data-file=-
fi
gcloud secrets add-iam-policy-binding paynest-api-key --member "serviceAccount:$SA" \
  --role roles/secretmanager.secretAccessor >/dev/null

gcloud artifacts repositories describe "$REPO" --location "$REGION" >/dev/null 2>&1 || \
  gcloud artifacts repositories create "$REPO" --repository-format docker --location "$REGION"
gcloud builds submit --tag "$IMAGE" .

COMMON_ENV="LLM_PROVIDER=vertex,GOOGLE_CLOUD_PROJECT=$PROJECT_ID,GOOGLE_CLOUD_LOCATION=$REGION"
# max-instances=1 because traces live in SQLite on the instance (see README: production storage).
gcloud run deploy paynest-api --image "$IMAGE" --region "$REGION" --service-account "$SA" \
  --set-env-vars "SERVICE=api,$COMMON_ENV" --set-secrets "API_KEY=paynest-api-key:latest" \
  --memory 1Gi --max-instances 1 --no-allow-unauthenticated
API_URL=$(gcloud run services describe paynest-api --region "$REGION" --format 'value(status.url)')

# The UI is public (live demo link) and talks to the API with the shared key.
# Because the API is not public, grant the UI's identity run.invoker on it.
gcloud run services add-iam-policy-binding paynest-api --region "$REGION" \
  --member "serviceAccount:$SA" --role roles/run.invoker >/dev/null
gcloud run deploy paynest-ui --image "$IMAGE" --region "$REGION" --service-account "$SA" \
  --set-env-vars "SERVICE=ui,API_URL=$API_URL,$COMMON_ENV" --set-secrets "API_KEY=paynest-api-key:latest" \
  --memory 1Gi --max-instances 2 --allow-unauthenticated
echo "UI:  $(gcloud run services describe paynest-ui --region "$REGION" --format 'value(status.url)')"
echo "API: $API_URL"
