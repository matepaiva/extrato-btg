# Configurar do zero: Meu Pluggy + BTG Empresas + envio automático

Passo a passo para quem vai usar a skill pela primeira vez. Leva uns 30 minutos.
Tudo que envolve login, senha, aceitar termos ou aprovar no banco é feito pelo próprio usuário; o Claude abre as telas e explica, mas não digita senha nem aprova nada.

## Pré-requisitos

- Conta BTG Empresas, com um usuário que tenha poder de representar a empresa (é ele quem aprova o compartilhamento no app do BTG).
- Uma conta Google (para entrar no Meu Pluggy e no Dashboard da Pluggy, e para o Gmail que envia os e-mails).
- Linux com Python 3 e systemd (o agendamento usa um timer de usuário do systemd).

## Como as peças se encaixam

```
App do BTG ──(Open Finance, você aprova)──> Meu Pluggy ──(conector "MeuPluggy")──> Dashboard Pluggy (aplicação Demo) ──API──> statement.py
```

Uma pessoa física não consegue chamar o Open Finance direto: só instituições autorizadas pelo Banco Central. O **Meu Pluggy** é a carteira gratuita da Pluggy que guarda a conexão com o banco; o **Dashboard da Pluggy** dá as credenciais de API; o conector **MeuPluggy** liga os dois. Para uso próprio não há custo.

## 1. Conectar o BTG no Meu Pluggy

1. Abra https://meu.pluggy.ai e clique em **Criar conta gratuita** (ou **Entrar**). O login é numa página `my-pluggy.us.auth0.com`; o mais simples é **Continuar com Google**.
2. Na tela **Overview**, clique em **Conectar minha conta**.
3. Aparece uma janela de **Termos e Política de Privacidade** → **Continuar** (decisão do usuário).
4. Na lista de instituições, abra a aba **Empresas** e escolha **BTGPactual Empresas** (não confundir com "BTGPactual Investimentos Empresas").
5. Preencha o que ele pedir (CNPJ da empresa e CPF do representante).
6. Você é levado ao **app ou site do BTG Empresas** para aprovar o compartilhamento pelo Open Finance:
   - deixe marcados **contas, saldos e transações/extrato**;
   - escolha o **maior prazo de validade** disponível (até 12 meses).
7. Volte ao Meu Pluggy e espere a conexão aparecer como **sincronizada**.

## 2. Criar as credenciais de API no Dashboard da Pluggy

1. Abra https://dashboard.pluggy.ai e entre com **a mesma conta Google**.
2. Vá em **Aplicações** → **Demo** ("Pluggy Demo App"). Essa aplicação já vem criada.
3. Copie o **Client ID** e o **Client Secret** da aplicação Demo. Guarde num lugar seguro: o secret dá acesso de leitura aos seus dados bancários. Se vazar, gere outro no próprio dashboard.

> O dashboard começa com um período de teste de 15 dias. A conexão e a API continuam funcionando depois disso; o que trava é editar a configuração. Por isso, faça os passos 2 e 3 dentro desses 15 dias.

## 3. Ligar o Meu Pluggy à aplicação Demo e pegar o Item ID

A API **não lista** as conexões de quem usa o Meu Pluggy (`/items` responde 403). O Item ID tem que ser copiado da tela.

1. Ainda em **Aplicações → Demo**, clique em **Conectar Conta**.
2. Tela de **Termos** do widget da Pluggy → **Continuar**.
3. Na busca de instituições, digite **MeuPluggy** e escolha esse conector. **Não** escolha o BTG direto: o conector MeuPluggy reaproveita a conexão do passo 1, sem pedir CPF nem nova aprovação no banco.
4. Aceite "Eu autorizo o acesso à minha conta em modo de visualização" → **Continuar**.
5. Tela **Verificação de Segurança** → **Conectar**. Abre uma aba do meu.pluggy.ai com **Autorizar acesso**.
6. Marque o **círculo** ao lado de **BTGPactual Empresas** (o botão só ativa depois disso) → **Autorizar**.
7. De volta ao dashboard, o item aparece em **Itens Conectados** como "MeuPluggy – Atualizado". Ao clicar nele:
   - o **Item ID** é o código longo (formato `xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx`) mostrado no card, e também aparece na barra de endereço como `?itemId=...`;
   - em **Contas Bancárias** aparecem as contas do BTG Empresas com número e saldo. O número da conta que você quer no extrato, **exatamente como aparece ali** (ex.: `01234567-8`), vai em `BTG_ACCOUNT`. Se houver mais de uma conta, só a de `BTG_ACCOUNT` entra no extrato.

## 4. Preencher o .env

```bash
mkdir -p -m 700 ~/.config/skills/extrato-btg
cp ~/.claude/skills/extrato-btg/env.example ~/.config/skills/extrato-btg/.env
chmod 600 ~/.config/skills/extrato-btg/.env
xdg-open ~/.config/skills/extrato-btg/.env   # ou abra no editor que preferir
```

Preencha tudo, **menos** `GMAIL_APP_PASSWORD` (passo 6). `ACCOUNTANT_EMAIL` é o e-mail da contabilidade que recebe o extrato; `YOUR_EMAIL` precisa ser um Gmail (é ele que envia).

## 5. Instalar o Python do script

```bash
python3 -m venv ~/extratos-btg/.venv
~/extratos-btg/.venv/bin/pip install reportlab openpyxl
```

## 6. Senha de app do Gmail

O script envia pelo seu Gmail usando uma **senha de app** (não é a senha da conta).

1. A conta Google precisa estar com a **verificação em duas etapas** ativada (myaccount.google.com → Segurança).
2. Abra https://myaccount.google.com/apppasswords, dê um nome (ex.: "extrato BTG") e crie. Aparecem 16 letras.
3. Rode num terminal e cole as 16 letras quando pedir (nada aparece na tela enquanto cola):
   ```bash
   bash ~/.claude/skills/extrato-btg/scripts/save-gmail-password.sh
   ```
   Ele salva no `.env` e testa o login, sem enviar e-mail. Deve terminar com "Login OK".

## 7. Primeiro teste

```bash
~/extratos-btg/.venv/bin/python ~/.claude/skills/extrato-btg/scripts/statement.py --test
```

Gera o mês passado e manda **só para `YOUR_EMAIL`**, com "[TESTE]" no assunto. Abra o PDF e a planilha Excel anexados e confira.

Na primeira vez não existe mês anterior registrado, então a conferência de saldo inicial não tem com o que comparar. Faça uma vez a conferência independente: abra o app do BTG, veja o **saldo de hoje** da conta e compare com o saldo que o dashboard mostra (passo 3.7). Se bater, os dados estão certos. A partir do segundo mês o script compara sozinho com o mês anterior.

## 8. Agendamento automático (dia 2 de cada mês)

Crie os dois arquivos mostrados na seção **Agendamento** do `SKILL.md` em `~/.config/systemd/user/` e ative:

```bash
systemctl --user daemon-reload
systemctl --user enable --now extrato-btg.timer
systemctl --user list-timers extrato-btg.timer    # mostra a próxima execução
```

Com `Persistent=true`, se o computador estiver desligado no dia 2, roda assim que ligar e você entrar.

Pronto: todo dia 2 o mês anterior é conferido e enviado à contabilidade com cópia para você. Se algo não bater, nada é enviado e você recebe um e-mail "⚠️ Extrato BTG NÃO enviado à contabilidade" com o motivo.

## Renovação (uma vez por ano)

O consentimento do Open Finance vence em até 12 meses. Quando vencer, o script avisa "conexão do BTG não está em dia". Abra meu.pluggy.ai → **Conexões** → BTGPactual Empresas → renovar/reconectar e aprove de novo no app do BTG. Se o Item ID mudar, repita o passo 3 e atualize `PLUGGY_ITEM_ID` no `.env`.
