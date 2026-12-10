#!/usr/bin/env bash
# Asks for the Gmail app password (hidden input), stores it in
# ~/.config/skills/extrato-btg/.env and tests the SMTP login (sends no email).
# Prompts are in Portuguese because the users of this tool are Brazilian.
set -euo pipefail
ENV_FILE="$HOME/.config/skills/extrato-btg/.env"
echo "Cole a senha de app do Gmail (16 letras) e tecle Enter."
echo "Nada vai aparecer enquanto você cola — é normal."
read -rs -p "Senha de app: " PASSWORD; echo
PASSWORD="${PASSWORD//[[:space:]]/}"
if [[ ! "$PASSWORD" =~ ^[a-zA-Z]{16}$ ]]; then
  echo "A senha deveria ter 16 letras (sem contar espaços); veio com ${#PASSWORD} caracteres. Nada foi salvo."; exit 1
fi
YOUR_EMAIL="$(grep -m1 '^YOUR_EMAIL=' "$ENV_FILE" | cut -d= -f2- || true)"
if [[ -z "$YOUR_EMAIL" ]]; then
  echo "Falta YOUR_EMAIL=<seu gmail> em $ENV_FILE. Nada foi salvo."; exit 1
fi
umask 077
grep -v '^GMAIL_APP_PASSWORD=' "$ENV_FILE" > "$ENV_FILE.tmp" || true
echo "GMAIL_APP_PASSWORD=$PASSWORD" >> "$ENV_FILE.tmp"
mv "$ENV_FILE.tmp" "$ENV_FILE"; chmod 600 "$ENV_FILE"
echo "Salva em $ENV_FILE. Testando login no Gmail..."
YOUR_EMAIL="$YOUR_EMAIL" GMAIL_APP_PASSWORD="$PASSWORD" python3 -I -c '
import os, smtplib
with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
    s.login(os.environ["YOUR_EMAIL"], os.environ["GMAIL_APP_PASSWORD"])
print("Login OK — o script já consegue enviar pelo seu Gmail.")
' || { echo "O Gmail recusou o login. Confira se copiou a senha de app certa e rode de novo."; exit 1; }
