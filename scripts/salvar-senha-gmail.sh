#!/usr/bin/env bash
# Pede a senha de app do Gmail (sem mostrar na tela), salva em ~/.config/skills/extrato-btg/.env
# e testa o login no SMTP do Gmail (não envia nenhum e-mail).
set -euo pipefail
ENV="$HOME/.config/skills/extrato-btg/.env"
echo "Cole a senha de app do Gmail (16 letras) e tecle Enter."
echo "Nada vai aparecer enquanto você cola — é normal."
read -rs -p "Senha de app: " SENHA; echo
SENHA="${SENHA//[[:space:]]/}"
if [[ ! "$SENHA" =~ ^[a-zA-Z]{16}$ ]]; then
  echo "A senha deveria ter 16 letras (sem contar espaços); veio com ${#SENHA} caracteres. Nada foi salvo."; exit 1
fi
SEU_EMAIL="$(grep -m1 '^SEU_EMAIL=' "$ENV" | cut -d= -f2- || true)"
if [[ -z "$SEU_EMAIL" ]]; then
  echo "Falta SEU_EMAIL=<seu gmail> em $ENV. Nada foi salvo."; exit 1
fi
umask 077
grep -v '^GMAIL_APP_PASSWORD=' "$ENV" > "$ENV.tmp" || true
echo "GMAIL_APP_PASSWORD=$SENHA" >> "$ENV.tmp"
mv "$ENV.tmp" "$ENV"; chmod 600 "$ENV"
echo "Salva em $ENV. Testando login no Gmail..."
SEU_EMAIL="$SEU_EMAIL" GMAIL_APP_PASSWORD="$SENHA" python3 -I -c '
import os, smtplib
with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
    s.login(os.environ["SEU_EMAIL"], os.environ["GMAIL_APP_PASSWORD"])
print("Login OK — o script já consegue enviar pelo seu Gmail.")
' || { echo "O Gmail recusou o login. Confira se copiou a senha de app certa e rode de novo."; exit 1; }
