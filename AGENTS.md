# AGENTS.md — `idekfx-bot` (Security Harness — Fase 1)

Guía operativa y controles defensivos para `treborzenemij7/idekfx-bot` (Python: `resumen_semanal.py`).

## 1. Regla Cero Secretos
- **Prohibido** leer, imprimir o hardcodear `.env`, tokens de Telegram (`^\d{8,10}:...`), claves de API financieras o credenciales de broker en código o logs. Usa variables de entorno.

## 2. Antigravity Security Harness (`.agents/`)
- **Gate `PreToolUse` (`.agents/hooks.json` + `.agents/scripts/security-guard.mjs`):**
  - **`deny`:** comandos destructivos (`rm -rf`, `Remove-Item -Recurse -Force`, `git push --force`, `git reset --hard`, `DROP TABLE`), instaladores ciegos (`curl | bash`, `irm | iex`), lectura de `.env` y fuga de tokens (incluyendo Telegram, AWS, GitHub, API keys).
  - **`force_ask` (HITL):** `sudo`/`chmod`/`chown`, cambios IAM/billing/borrado en nube y escritura sobre `.env*`.
- **Skills curadas (`.agents/skills/`):** `diagram-design` + 5 skills defensivas (`securing-agentic-ai-tool-invocation`, `auditing-mcp-servers-for-tool-poisoning`, `detecting-indirect-prompt-injection`, `implementing-secret-scanning-with-gitleaks`, `detecting-aws-credential-exposure-with-trufflehog`).
- **Verification Gates:** Probar siempre en rojo el Security Gate antes de confiar en verde; no ocultar exit codes detrás de pipes (`cmd | head`).
