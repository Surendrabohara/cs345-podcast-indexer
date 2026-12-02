#!/usr/bin/env bash
# One command: remove everything Terraform created. The shared Speech, Language and Search services are untouched.
set -euo pipefail
cd "$(dirname "$0")"
terraform destroy -auto-approve
