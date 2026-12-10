#!/usr/bin/env bash
# Fails when a migration names a schema or touches Supabase's own schemas. Previews apply the migrations to pr_<number>
# by setting search_path, as postgres on the prod database: a qualified name (public.x, auth.users) would hit prod.
# Reading through functions (auth.uid(), references auth.users, delete from auth.users in delete_account) is allowed.
# Run by CI and again by the preview deploy. It guards against mistakes, not against someone with push access.
set -euo pipefail
shared='(auth|storage|cron|extensions|realtime|vault)'
pattern="\bpublic\s*\.|\"public\"|search_path\s*(=|to)|set schema|\bon\s+$shared\s*\.|\b(create|alter|drop)\b[^;]*\b$shared\s*\.\s*[a-z_]+\s*([^a-z_(]|\$)|\b(insert\s+into|update)\s+$shared\s*\.|alter\s+(role|database|default\s+privileges)"
if grep -rniE "$pattern" "$(dirname "$0")/migrations"; then
  echo "::error::a migration names a schema or changes a shared schema (see supabase/check-migrations.sh)"
  exit 1
fi
