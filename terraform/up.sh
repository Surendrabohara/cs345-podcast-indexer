#!/usr/bin/env bash
# One command: create the environment, then deploy the app code to it.
set -euo pipefail
cd "$(dirname "$0")"
terraform init -input=false
terraform apply -auto-approve
APP=$(terraform output -raw web_app_name)
RG=$(terraform output -raw resource_group)
cd ..
rm -f deploy.zip
zip -rq deploy.zip . -x ".env" ".venv/*" ".git/*" "data/*" "*.m4a" "*.wav" "terraform/.terraform/*" "terraform/*.tfstate*" "terraform/terraform.tfvars" "*/__pycache__/*" "__pycache__/*" ".pytest_cache/*" "deploy.zip"
az webapp deploy -g "$RG" -n "$APP" --src-path deploy.zip --type zip
echo "Live at: $(cd terraform && terraform output -raw web_app_url)"
