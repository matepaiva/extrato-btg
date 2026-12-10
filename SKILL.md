---
name: extrato-btg
description: Monthly bank statement for a BTG Empresas (Brazilian business) account via Meu Pluggy / Open Finance, as PDF and Excel checked to the cent, emailed automatically to the accountant on the 2nd of every month. Use when the user asks for the BTG statement (extrato), a month's balance or transactions for the company, to resend a statement to the accountant (contabilidade), whether the automatic run on the 2nd worked, to set this up for the first time, or when the Meu Pluggy / Open Finance connection to BTG expires or fails.
---

# Monthly BTG Empresas statement

The user is Brazilian: talk to them in Portuguese. Everything the accountant reads (PDF, Excel, email) is in Brazilian Portuguese on purpose.

## What exists

- Data: Meu Pluggy (meu.pluggy.ai) → "MeuPluggy" connector in the Demo application of the Pluggy Dashboard (dashboard.pluggy.ai) → `api.pluggy.ai`. Free for personal use.
- Config and credentials: `~/.config/skills/extrato-btg/.env` (chmod 600), outside the skill folder. Template with every field: `env.example` in this folder. Never show the values in chat.
- Only the account in `BTG_ACCOUNT` goes into the statement, PDF and email. Any other account in the same connection is ignored and never mentioned.
- Scripts (in this skill): `scripts/statement.py` and `scripts/save-gmail-password.sh`. They run with the venv Python at `~/extratos-btg/.venv` (needs `reportlab` and `openpyxl`).
- Output in `~/extratos-btg/`: `YYYY-MM_extrato-BTG-Empresas.pdf`, `YYYY-MM_extrato-BTG-Empresas.xlsx` (sheets Resumo and Lançamentos, numeric values), `YYYY-MM_conta-<number>.csv`, `YYYY-MM_resumo.txt`; `saldos.json` (closing balance of each month) and `enviados.json` (months already sent to the accountant).
- Gmail app password: the user runs `bash ~/.claude/skills/extrato-btg/scripts/save-gmail-password.sh` in a terminal themselves (open it with run_in_terminal; they paste the password, Claude never sees it). It tests the login without sending anything.

## First-time setup

Full screen-by-screen guide in `CONFIGURAR.md` (pt-BR, because the BTG and Meu Pluggy screens are in Portuguese). When the user is setting up from scratch, follow it and guide them; logins, terms, BTG approval and passwords are always done by the user. Summary:

1. Meu Pluggy: connect **BTGPactual Empresas** (Empresas tab) and approve in the BTG app.
2. Pluggy Dashboard → Applications → Demo: copy Client ID and Client Secret.
3. Demo → Conectar Conta → **MeuPluggy** connector → authorize → copy the Item ID (the API does not list Meu Pluggy items: 403) and the account number.
4. `.env` from `env.example`; venv with reportlab and openpyxl; Gmail app password via `save-gmail-password.sh`.
5. `--test`, compare today's balance in the BTG app with Pluggy, enable the timer.

## Commands

```bash
~/extratos-btg/.venv/bin/python ~/.claude/skills/extrato-btg/scripts/statement.py YYYY-MM           # only generate
~/extratos-btg/.venv/bin/python ~/.claude/skills/extrato-btg/scripts/statement.py YYYY-MM --test    # generate and email only YOUR_EMAIL
~/extratos-btg/.venv/bin/python ~/.claude/skills/extrato-btg/scripts/statement.py --send            # last month; email the accountant if every check passes
```

No month = last full month. `--send` never resends a month listed in `enviados.json`. To resend on purpose, get explicit confirmation from the user, then email the files through Gmail (or remove the month from `enviados.json` and run again).

## Schedule

systemd user timer `extrato-btg.timer` → every 2nd at 09:00, `Persistent=true` (if the computer is off, it runs at the next login). Runs `statement.py --send`.

`~/.config/systemd/user/extrato-btg.service`:
```ini
[Unit]
Description=Monthly BTG Empresas statement
Wants=network-online.target
After=network-online.target
[Service]
Type=oneshot
ExecStartPre=/bin/sh -c 'for i in $(seq 1 30); do getent hosts api.pluggy.ai >/dev/null && exit 0; sleep 10; done; exit 0'
ExecStart=%h/extratos-btg/.venv/bin/python -I %h/.claude/skills/extrato-btg/scripts/statement.py --send
```
`~/.config/systemd/user/extrato-btg.timer`:
```ini
[Timer]
OnCalendar=*-*-02 09:00:00
Persistent=true
RandomizedDelaySec=5min
[Install]
WantedBy=timers.target
```
Enable: `systemctl --user daemon-reload && systemctl --user enable --now extrato-btg.timer`.

- Status: `systemctl --user list-timers extrato-btg.timer` and `journalctl --user -u extrato-btg.service -n 50`.
- Checks pass: email to `ACCOUNTANT_EMAIL`, Cc `YOUR_EMAIL`, with PDF and Excel attached.
- Checks fail: nothing goes to the accountant; `YOUR_EMAIL` gets "⚠️ Extrato BTG NÃO enviado à contabilidade" with the reason.

## Checks (the script stops without writing anything if one fails)

1. Item status UPDATED and synced less than 36 h ago.
2. No duplicate transaction and none outside the month; sum of the parts = total.
3. Opening balance of the month = previous month's closing balance recorded in `saldos.json`.
4. The month is over.

Closing balance = current balance − transactions after the month; opening balance = closing − net movement. All Decimal.

## Rules

- **Numbers must never be wrong.** Never write an amount, sum or count from memory. Every number shown in chat comes from code run on the CSV/API, including summaries and tables. When in doubt, recompute.
- PDF and Excel are for third parties: no technical notes (e.g. a "conferência" line) in them. Both always have the same content; when changing one, change the other.
- Email to the accountant: subject `Extrato BTG Empresas – <mês>/<ano> – <COMPANY_NAME_SUBJECT>`; short body with account, period, company and CNPJ; signed `YOUR_NAME`.
- To check the balance independently, ask the user for **today's** balance in the BTG app (easier than a past date) and compare with the account `balance` in Pluggy.

## When the connection expires ("conexão do BTG não está em dia")

Open Finance consent lasts up to 12 months. The user opens meu.pluggy.ai → Conexões → BTG Empresas → renew/reconnect (BTG app approval is theirs). If the item ID changes: Pluggy Dashboard → Demo → Conectar Conta → **MeuPluggy** connector → authorize → copy the new Item ID into `PLUGGY_ITEM_ID` in `.env`. Then run `statement.py --send` for the pending month.
