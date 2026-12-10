# extrato-btg

Skill para o [Claude Code](https://claude.com/claude-code) que puxa todo mês o extrato de uma conta **BTG Empresas** pelo **Open Finance** (via [Meu Pluggy](https://meu.pluggy.ai), gratuito para uso próprio), confere os números ao centavo e envia **PDF + Excel** para a contabilidade por e-mail, automaticamente, todo dia 2.

## O que faz

- Baixa os lançamentos do mês anterior completo pela API da Pluggy.
- Gera três arquivos: **PDF** (saldo, resumo e lançamentos), **Excel** (abas Resumo e Lançamentos, com valores numéricos) e CSV.
- Confere antes de gerar qualquer coisa:
  - conexão com o banco atualizada nas últimas 36 h;
  - nenhum lançamento duplicado ou fora do mês;
  - soma das partes igual ao total;
  - saldo inicial do mês igual ao saldo final do mês anterior já registrado (pega lançamento faltando).
- Se tudo bater, envia para a contabilidade com cópia para você. Se algo falhar, **não envia nada** e manda um aviso só para você com o motivo.
- Nunca reenvia um mês que já foi enviado.
- Todos os valores são calculados com `Decimal` (sem erro de arredondamento).

## Requisitos

- Conta **BTG Empresas** e um usuário com poder de aprovar o compartilhamento no app do BTG.
- Conta no **Meu Pluggy** e no **Dashboard da Pluggy** (gratuitas).
- **Gmail** com verificação em duas etapas (o envio usa uma senha de app).
- **Linux** com Python 3 e systemd (o agendamento usa um timer de usuário).
- Claude Code (opcional: os scripts também rodam sozinhos pela linha de comando).

## Instalação

```bash
git clone https://github.com/matepaiva/extrato-btg ~/.claude/skills/extrato-btg
```

Depois siga o passo a passo em [CONFIGURAR.md](CONFIGURAR.md): conectar o BTG no Meu Pluggy, pegar as credenciais e o Item ID, preencher o `.env`, configurar o Gmail e ativar o agendamento. Leva uns 30 minutos.

Com a skill instalada, dá para pedir ao Claude Code coisas como "puxa o extrato do BTG de outubro", "reenvia o extrato de novembro para a contabilidade" ou "o envio do dia 2 rodou?".

## Uso pela linha de comando

```bash
PY=~/extratos-btg/.venv/bin/python
S=~/.claude/skills/extrato-btg/scripts/extrato.py

$PY $S 2026-11            # só gera os arquivos
$PY $S 2026-11 --teste    # gera e envia só para você
$PY $S --enviar           # mês passado; envia à contabilidade se tudo conferir
```

## Onde ficam as coisas

| O quê | Onde |
|---|---|
| Skill e scripts | `~/.claude/skills/extrato-btg/` |
| Credenciais e configuração | `~/.config/skills/extrato-btg/.env` (modelo em [env.exemplo](env.exemplo)) |
| Extratos gerados, saldos e histórico de envios | `~/extratos-btg/` |

As credenciais ficam **fora** da pasta da skill de propósito, para não irem junto quando a pasta for copiada ou publicada.

## Limitações

- Só Linux (systemd). Em macOS daria para adaptar o agendamento com `launchd`.
- Envio só por Gmail (SMTP com senha de app).
- Os nomes das categorias foram ajustados ao que o BTG Empresas envia pelo Open Finance; outros bancos podem precisar de ajuste.
- O consentimento do Open Finance vence em até 12 meses e precisa ser renovado no Meu Pluggy (o script avisa quando isso acontecer).

## Aviso

Projeto pessoal, sem relação com o BTG Pactual nem com a Pluggy. Confira os extratos antes de confiar neles para fins contábeis.

## Licença

[MIT](LICENSE)
