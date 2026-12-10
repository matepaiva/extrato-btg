# extrato-btg

> 🇧🇷 [Leia em português](README.pt-BR.md)

A [Claude Code](https://claude.com/claude-code) skill that pulls the monthly bank statement of a **BTG Empresas** business account through Brazil's **Open Finance** (via [Meu Pluggy](https://meu.pluggy.ai), free for personal use), checks every number to the cent, and emails a **PDF + Excel** statement to the company's accountant automatically on the 2nd of every month.

## Brazil only

This project only makes sense for **Brazilian companies**:

- **BTG Empresas** is the business account of BTG Pactual, a Brazilian bank.
- **Open Finance Brasil** is the Central Bank's data-sharing system. Only authorized institutions can call it, so the data comes through **Pluggy**, a Brazilian aggregator, using its free **Meu Pluggy** wallet.
- The workflow it automates is Brazilian practice: small companies send their monthly bank statement to an outsourced accountant (*contabilidade*), identified by the company's **CNPJ** (Brazilian company registration number).

### Why some parts are in Portuguese

The code, this README and the skill instructions are in English. These parts are in **Brazilian Portuguese on purpose**:

| Part | Why |
|---|---|
| PDF, Excel, email to the accountant | They are read by a Brazilian accountant. |
| Console messages, alerts, the Gmail password prompt | They are read by the Brazilian business owner who runs the tool. |
| [CONFIGURAR.md](CONFIGURAR.md) (setup guide) | It walks through the Meu Pluggy, Pluggy and BTG screens, which are in Portuguese. |
| Output file names (`extrato`, `resumo`, `saldos`…) | They end up in the accountant's and owner's folders. |

## What it does

- Downloads last month's transactions from the Pluggy API (cursor-paginated `/v2/transactions`).
- Writes three files: **PDF** (balance, summary, transactions), **Excel** (Resumo and Lançamentos sheets with real numeric and date cells) and CSV.
- Runs four checks **before writing anything**:
  1. the bank connection was synced in the last 36 hours and has no error;
  2. no duplicate transaction and none outside the month;
  3. the sum of the parts (yield, own-account transfers, everything else) equals the total;
  4. this month's opening balance equals last month's closing balance already on record, which catches a missing or altered transaction.
- Computes balances backwards from the live balance: closing = current − transactions after the month; opening = closing − net movement.
- If every check passes, emails the accountant with you in Cc. If anything fails, **sends nothing** to the accountant and emails only you with the reason.
- Never sends the same month twice.
- All amounts use Python's `Decimal`, so there are no floating-point rounding errors.

## Requirements

- A **BTG Empresas** account and a user allowed to approve data sharing in the BTG app.
- Free accounts on **Meu Pluggy** and the **Pluggy Dashboard**.
- **Gmail** with 2-step verification (sending uses an app password).
- **Linux** with Python 3 and systemd (scheduling uses a user timer).
- Claude Code (optional: the scripts also run on their own from the command line).

## Install in Claude Code

Claude Code loads as a personal skill every folder inside `~/.claude/skills/` that contains a `SKILL.md`. Installing means putting this folder there, named `extrato-btg`. This works for Claude Code in the terminal and in the desktop app.

**1. Download the skill into the skills folder**

With git (recommended, so you can update later with `git pull`):

```bash
mkdir -p ~/.claude/skills
git clone https://github.com/matepaiva/extrato-btg ~/.claude/skills/extrato-btg
```

Without git: on the repository page, click **Code → Download ZIP**, unzip it and rename the folder to `extrato-btg` (GitHub names it `extrato-btg-main`). Move it to `~/.claude/skills/` so the file ends up at `~/.claude/skills/extrato-btg/SKILL.md`.

**2. Start a new Claude Code session**

Skills are loaded when a session starts, so a session that was already open will not see the new skill. To check, ask Claude "which skills do you have?" and look for `extrato-btg`.

**3. Set up the accounts (once)**

Follow [CONFIGURAR.md](CONFIGURAR.md) (in Portuguese): connect BTG in Meu Pluggy, get the credentials and the Item ID, fill in the `.env`, set up Gmail and enable the schedule. It takes about 30 minutes. You can also ask Claude "me ajuda a configurar a skill extrato-btg" and do it together; logins, passwords and bank approvals always stay with you.

**4. Use it**

Claude uses the skill on its own when a request matches it, for example:

- "puxa o extrato do BTG de outubro"
- "reenvia o extrato de novembro para a contabilidade"
- "o envio do dia 2 rodou?"
- "a conexão do Meu Pluggy venceu, me ajuda a renovar"

You can also call it by name by typing `/extrato-btg`.

**Update**

```bash
git -C ~/.claude/skills/extrato-btg pull
```

Your credentials and statements are not affected, because they live outside this folder.

## Command line

```bash
PY=~/extratos-btg/.venv/bin/python
S=~/.claude/skills/extrato-btg/scripts/statement.py

$PY $S 2026-11           # only generate the files
$PY $S 2026-11 --test    # generate and email only you
$PY $S --send            # last month; email the accountant if every check passes
```

Exit codes: `0` ok, `2` a check failed, `3` unexpected error.

## Where things live

| What | Where |
|---|---|
| Skill and scripts | `~/.claude/skills/extrato-btg/` |
| Credentials and settings | `~/.config/skills/extrato-btg/.env` (template: [env.example](env.example)) |
| Generated statements, balance ledger, send log | `~/extratos-btg/` |

Credentials are kept **outside** the skill folder on purpose, so they never travel with it when the folder is copied or published.

## Limitations

- Linux only (systemd). On macOS the schedule could be ported to `launchd`.
- Sends through Gmail only (SMTP with an app password).
- Transaction category labels are tuned to what BTG Empresas sends through Open Finance; other banks may need adjustments.
- Open Finance consent expires after up to 12 months and must be renewed in Meu Pluggy (the script warns you when that happens).

## Disclaimer

Personal project, not affiliated with BTG Pactual or Pluggy. Review the statements before relying on them for accounting.

## License

[MIT](LICENSE)
