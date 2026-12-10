---
name: extrato-btg
description: Extrato mensal de uma conta BTG Empresas via Meu Pluggy (Open Finance), em PDF conferido ao centavo, com envio automático por e-mail à contabilidade todo dia 2. Use quando o usuário pedir extrato do BTG, saldo/movimentação de um mês da empresa, reenviar extrato para a contabilidade, conferir se o envio automático do dia 2 rodou, configurar isso pela primeira vez, ou quando a conexão do Meu Pluggy/Open Finance com o BTG vencer ou der erro.
---

# Extrato mensal BTG Empresas

## O que existe

- Dados: Meu Pluggy (meu.pluggy.ai) → conector "MeuPluggy" na aplicação Demo do Dashboard Pluggy (dashboard.pluggy.ai) → API `api.pluggy.ai`. Gratuito para uso próprio.
- Configuração e credenciais: `~/.config/skills/extrato-btg/.env` (chmod 600), fora da skill. Modelo com todos os campos: `env.exemplo` nesta pasta. Nunca mostrar os valores no chat.
- Só a conta definida em `BTG_CONTA` entra no extrato, no PDF e no e-mail. Qualquer outra conta da mesma conexão é ignorada e não é mencionada.
- Scripts (nesta skill): `scripts/extrato.py` e `scripts/salvar-senha-gmail.sh`. Rodam com o Python do venv `~/extratos-btg/.venv` (precisa de `reportlab` e `openpyxl`).
- Saídas em `~/extratos-btg/`: `AAAA-MM_extrato-BTG-Empresas.pdf`, `AAAA-MM_extrato-BTG-Empresas.xlsx` (abas Resumo e Lançamentos, valores numéricos), `AAAA-MM_conta-<numero>.csv`, `AAAA-MM_resumo.txt`; `saldos.json` (saldo final de cada mês) e `enviados.json` (meses já enviados à contabilidade).
- Senha de app do Gmail: o próprio usuário roda `bash ~/.claude/skills/extrato-btg/scripts/salvar-senha-gmail.sh` num terminal (abrir com run_in_terminal; ele cola a senha, o Claude nunca vê). O script testa o login sem enviar nada.

## Configurar pela primeira vez

Passo a passo completo, tela por tela, em `CONFIGURAR.md` (nesta pasta). Quando o usuário for configurar do zero, seguir esse arquivo e guiá-lo; login, termos, aprovação no BTG e senhas são sempre feitos por ele. Resumo:

1. Meu Pluggy: conectar **BTGPactual Empresas** (aba Empresas) e aprovar no app do BTG.
2. Dashboard Pluggy → Aplicações → Demo: copiar Client ID e Client Secret.
3. Demo → Conectar Conta → conector **MeuPluggy** → autorizar → copiar o Item ID (a API não lista itens do Meu Pluggy: dá 403) e o número da conta.
4. `.env` a partir do `env.exemplo`; venv com reportlab e openpyxl; senha de app do Gmail via `salvar-senha-gmail.sh`.
5. `--teste`, conferência do saldo de hoje no app do BTG, e ativar o timer.

## Comandos

```bash
~/extratos-btg/.venv/bin/python ~/.claude/skills/extrato-btg/scripts/extrato.py AAAA-MM            # só gera
~/extratos-btg/.venv/bin/python ~/.claude/skills/extrato-btg/scripts/extrato.py AAAA-MM --teste    # gera e manda só para SEU_EMAIL
~/extratos-btg/.venv/bin/python ~/.claude/skills/extrato-btg/scripts/extrato.py --enviar           # mês passado; envia à contabilidade se tudo conferir
```

Sem mês = mês anterior completo. `--enviar` nunca reenvia um mês que está em `enviados.json`; para reenviar de propósito, pedir confirmação explícita ao usuário e enviar pelo Gmail com o PDF anexado (ou tirar o mês de `enviados.json` e rodar de novo).

## Agendamento

systemd user timer `extrato-btg.timer` → todo dia 2 às 09:00, `Persistent=true` (se o PC estiver desligado, roda quando ligar). Executa `extrato.py --enviar`.

`~/.config/systemd/user/extrato-btg.service`:
```ini
[Unit]
Description=Extrato mensal BTG Empresas
[Service]
Type=oneshot
ExecStart=%h/extratos-btg/.venv/bin/python -I %h/.claude/skills/extrato-btg/scripts/extrato.py --enviar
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
Ativar: `systemctl --user daemon-reload && systemctl --user enable --now extrato-btg.timer`.

- Status: `systemctl --user list-timers extrato-btg.timer` e `journalctl --user -u extrato-btg.service -n 50`.
- Com conferência ok: e-mail para `EMAIL_CONTABIL` com cópia para `SEU_EMAIL`, com o PDF e o Excel anexados.
- Com falha: nada vai para a contabilidade; `SEU_EMAIL` recebe "⚠️ Extrato BTG NÃO enviado à contabilidade" com o motivo.

## Conferências (o script para sem gerar nada se falhar)

1. Conexão do item com status UPDATED e sincronizada há < 36 h.
2. Sem lançamento duplicado ou fora do mês; soma das partes = total.
3. Saldo inicial do mês = saldo final do mês anterior registrado em `saldos.json`.
4. Mês já terminado.

Saldo final = saldo atual − lançamentos depois do mês; saldo inicial = saldo final − movimento do mês. Tudo em Decimal.

## Regras

- **Números nunca podem sair errados.** Nunca escrever valor, soma ou contagem de cabeça. Todo número mostrado no chat vem de cálculo feito por código sobre o CSV/API, inclusive em resumos e tabelas. Na dúvida, recalcular.
- PDF e Excel são para terceiros: nada de notas técnicas (ex.: linha de "conferência") neles. Os dois têm sempre o mesmo conteúdo; ao mudar um, mudar o outro.
- E-mail à contabilidade: assunto `Extrato BTG Empresas – <mês>/<ano> – <EMPRESA_NOME_ASSUNTO>`; corpo curto citando conta, período, empresa e CNPJ; assinatura `SEU_NOME`.
- Para conferir o saldo de forma independente, pedir ao usuário o saldo **de hoje** no app do BTG (mais fácil que saldo de data passada) e comparar com o `balance` da conta no Pluggy.

## Quando a conexão vencer (aviso "conexão do BTG não está em dia")

O consentimento Open Finance vale até 12 meses. O usuário abre meu.pluggy.ai → Conexões → BTG Empresas → renovar/reconectar (a aprovação no app do BTG é dele). Se o item mudar de ID, no Dashboard Pluggy → aplicação Demo → Conectar Conta → conector **MeuPluggy** → autorizar → copiar o novo Item ID para `PLUGGY_ITEM_ID` no `.env`. Depois rodar `extrato.py --enviar` para o mês pendente.
