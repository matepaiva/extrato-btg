#!/usr/bin/env python3
"""Extrato mensal BTG Empresas via Meu Pluggy (Open Finance).

Uso: ~/extratos-btg/.venv/bin/python ~/.claude/skills/extrato-btg/scripts/extrato.py [AAAA-MM] [--enviar | --teste]
  (padrão: mês passado; --enviar manda à contabilidade se tudo conferir, com cópia
   para você, e avisa você por e-mail se falhar; --teste manda só para você)

Gera em ~/extratos-btg/:
  AAAA-MM_conta-<numero>.csv        lançamentos da conta (só BTG_CONTA do .env)
  AAAA-MM_extrato-BTG-Empresas.pdf  saldo + resumo + lançamentos
  AAAA-MM_extrato-BTG-Empresas.xlsx mesmo conteúdo em Excel (abas Resumo e Lançamentos)
  AAAA-MM_resumo.txt
e registra o saldo final de cada mês em saldos.json.

Todos os valores são calculados com Decimal (centavos exatos). O script PARA
sem gerar nada se qualquer conferência falhar:
  1. conexão desatualizada (sincronizada há mais de 36 h ou com erro);
  2. lançamento duplicado ou fora do período;
  3. soma das partes (rendimentos + entre contas + demais) diferente do total;
  4. saldo inicial deste mês diferente do saldo final do mês anterior já
     registrado em saldos.json (é a conferência que pega lançamento faltando).
Saldo final do mês = saldo atual - lançamentos depois do mês.
Saldo inicial = saldo final - movimento do mês.
"""
import calendar, csv, datetime as dt, json, sys, urllib.parse, urllib.request
from decimal import Decimal
from pathlib import Path

ENV = Path.home() / ".config/skills/extrato-btg/.env"
OUT = Path.home() / "extratos-btg"
LEDGER = OUT / "saldos.json"
API = "https://api.pluggy.ai"
CENT = Decimal("0.01")

CAT = {"Proceeds interests and dividends": "Rendimento", "Transfer - TED": "TED", "Transfer - PIX": "Pix",
       "Same person transfer": "Entre contas próprias", "Services": "Serviços"}


class ConferenciaFalhou(Exception):
    pass


def env():
    d = {}
    for line in ENV.read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            d[k.strip()] = v.strip()
    return d


def req(path, key=None, body=None):
    h = {"Content-Type": "application/json", "Accept": "application/json"}
    if key:
        h["X-API-KEY"] = key
    r = urllib.request.Request(API + path, data=json.dumps(body).encode() if body else None, headers=h)
    with urllib.request.urlopen(r, timeout=60) as f:
        return json.load(f)


def money(x):
    # str() evita erro de ponto flutuante na conversão para Decimal
    return Decimal(str(x)).quantize(CENT)


def transacoes(key, account_id, ini, fim):
    out, cursor = [], None
    while True:
        p = {"accountId": account_id, "dateFrom": ini.isoformat(), "dateTo": fim.isoformat()}
        if cursor:
            p["cursor"] = cursor
        r = req("/v2/transactions?" + urllib.parse.urlencode(p), key)
        out += r["results"]
        nxt = r.get("next")
        if not nxt:
            break
        if nxt.startswith(("http", "/")):
            cursor = urllib.parse.parse_qs(urllib.parse.urlparse(nxt).query).get("cursor", [None])[0]
            if not cursor:
                raise ConferenciaFalhou(f"paginação inesperada: {nxt}")
        else:
            cursor = nxt
    for t in out:
        t["valor"] = money(t["amount"])
        t["dia"] = dt.date.fromisoformat(t["date"][:10])
    return sorted(out, key=lambda t: (t["date"], t["id"]))


def brl(v, sinal=True):
    s = f"{abs(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return (("+" if v >= 0 else "−") if sinal else ("−" if v < 0 else "")) + s


def br(d):
    return d.strftime("%d/%m/%Y")


def conferir_conta(acc, txs, depois, ini, fim, ledger):
    num = acc["number"]
    ids = [t["id"] for t in txs]
    if len(ids) != len(set(ids)):
        raise ConferenciaFalhou(f"conta {num}: lançamento duplicado")
    fora = [t for t in txs if not ini <= t["dia"] <= fim]
    if fora:
        raise ConferenciaFalhou(f"conta {num}: {len(fora)} lançamento(s) fora de {br(ini)}–{br(fim)}")
    if any(t["dia"] <= fim for t in depois):
        raise ConferenciaFalhou(f"conta {num}: lançamento do período veio na busca posterior")

    grupos = {"rend": [], "proprias": [], "outras": []}
    for t in txs:
        c = CAT.get(t.get("category") or "", t.get("category") or "")
        g = "rend" if c == "Rendimento" else "proprias" if c == "Entre contas próprias" else "outras"
        grupos[g].append(t)
    soma = {g: sum((t["valor"] for t in v), Decimal(0)) for g, v in grupos.items()}
    liquido = sum((t["valor"] for t in txs), Decimal(0))
    if soma["rend"] + soma["proprias"] + soma["outras"] != liquido:
        raise ConferenciaFalhou(f"conta {num}: soma das partes ≠ total")

    saldo_atual = money(acc["balance"])
    saldo_final = saldo_atual - sum((t["valor"] for t in depois), Decimal(0))
    saldo_inicial = saldo_final - liquido

    ant = (ini - dt.timedelta(days=1)).strftime("%Y-%m")
    ref = ledger.get(num, {}).get(ant)
    if ref is not None:
        if Decimal(ref) != saldo_inicial:
            raise ConferenciaFalhou(
                f"conta {num}: saldo inicial calculado R$ {brl(saldo_inicial, False)} ≠ saldo final de {ant} "
                f"registrado R$ {brl(Decimal(ref), False)} (diferença R$ {brl(saldo_inicial - Decimal(ref))}). "
                "Provável lançamento faltando ou alterado.")
        cadeia = f"confere com o saldo final de {ant} já registrado"
    else:
        cadeia = f"sem registro de {ant} para comparar: confira uma vez no app do BTG"
    return dict(num=num, txs=txs, grupos=grupos, soma=soma, liquido=liquido, saldo_atual=saldo_atual,
                saldo_final=saldo_final, saldo_inicial=saldo_inicial, cadeia=cadeia)


def salvar_csv(r, path):
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["data", "descricao", "valor", "tipo", "categoria"])
        for t in r["txs"]:
            w.writerow([t["dia"].isoformat(), t.get("description", ""), str(t["valor"]).replace(".", ","),
                        t.get("type", ""), t.get("category") or ""])


def gerar_pdf(r, ini, fim, path, empresa):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    st = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=st["Title"], fontSize=16, spaceAfter=2)
    sub = ParagraphStyle("sub", parent=st["Normal"], fontSize=9, textColor=colors.HexColor("#555555"), alignment=1)
    h2 = ParagraphStyle("h2", parent=st["Heading2"], fontSize=12, spaceBefore=10, spaceAfter=6)
    note = ParagraphStyle("n", parent=st["Normal"], fontSize=8, textColor=colors.HexColor("#555555"))
    navy, light = colors.HexColor("#1f2a44"), colors.HexColor("#eef1f6")
    meses = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()
    titulo = f"Extrato BTG Empresas — {meses[ini.month - 1]}/{ini.year}"

    def tabela(rows, widths):
        t = Table(rows, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([
            ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9), ("FONT", (0, 1), (-1, -1), "Helvetica", 9),
            ("BACKGROUND", (0, 0), (-1, 0), navy), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("ALIGN", (1, 0), (1, -1), "RIGHT"),
            ("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 10), ("BACKGROUND", (0, -1), (-1, -1), light),
            ("LINEABOVE", (0, -1), (-1, -1), 0.8, colors.black),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), 4)]))
        return t

    W = [110 * mm, 40 * mm]
    s = [Paragraph(titulo, h1),
         Paragraph(f"{empresa} · Conta {r['num']} · {br(ini)} a {br(fim)}", sub), Spacer(1, 8),
         Paragraph("Saldo", h2),
         tabela([["", "Valor (R$)"],
                 [f"Saldo em {br(ini - dt.timedelta(days=1))}", brl(r["saldo_inicial"], False)],
                 ["Movimento do mês", brl(r["liquido"])],
                 [f"Saldo em {br(fim)}", brl(r["saldo_final"], False)]], W),
         Paragraph("Resumo do mês", h2)]
    res = [["Item", "Valor (R$)"]] + [[t.get("description", ""), brl(t["valor"])] for t in r["grupos"]["outras"]]
    if r["grupos"]["rend"]:
        res.append([f"Rendimentos ({len(r['grupos']['rend'])} lançamentos)", brl(r["soma"]["rend"])])
    if r["grupos"]["proprias"]:
        res.append([f"Entre contas próprias ({len(r['grupos']['proprias'])} lançamentos)", brl(r["soma"]["proprias"])])
    res.append(["Movimento do mês", brl(r["liquido"])])
    s.append(tabela(res, W))

    s.append(Paragraph(f"Lançamentos ({len(r['txs'])})", h2))
    rows = [["Data", "Descrição", "Valor (R$)", "Categoria"]]
    destaque = []
    for i, t in enumerate(r["txs"], 1):
        c = CAT.get(t.get("category") or "", t.get("category") or "")
        rows.append([t["dia"].strftime("%d/%m"), t.get("description", ""), brl(t["valor"]), c])
        if t in r["grupos"]["outras"]:
            destaque.append(i)
    t2 = Table(rows, colWidths=[16 * mm, 82 * mm, 28 * mm, 48 * mm], repeatRows=1)
    sty = [("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8.5), ("FONT", (0, 1), (-1, -1), "Helvetica", 8.5),
           ("ALIGN", (2, 0), (2, -1), "RIGHT"), ("BACKGROUND", (0, 0), (-1, 0), navy),
           ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
           ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#d0d4dc")),
           ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 3)]
    for i in destaque:
        sty += [("FONT", (0, i), (-1, i), "Helvetica-Bold", 8.5),
                ("BACKGROUND", (0, i), (-1, i), colors.HexColor("#fff6dd"))]
    t2.setStyle(TableStyle(sty))
    s += [t2, Spacer(1, 6),
          Paragraph(f"Fonte: Open Finance via Meu Pluggy · gerado em {br(dt.date.today())}", note)]
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                      bottomMargin=16 * mm, title=titulo).build(s)


def gerar_xlsx(r, ini, fim, path, empresa):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    meses = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()
    titulo = f"Extrato BTG Empresas — {meses[ini.month - 1]}/{ini.year}"
    NUM = '#,##0.00;-#,##0.00'
    cab_font, cab_fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F2A44")
    tot_fill, dest_fill = PatternFill("solid", fgColor="EEF1F6"), PatternFill("solid", fgColor="FFF6DD")
    bold = Font(bold=True)

    def cabecalho(ws, linha, nomes):
        for c, n in enumerate(nomes, 1):
            cel = ws.cell(linha, c, n)
            cel.font, cel.fill = cab_font, cab_fill

    def topo(ws):
        ws["A1"] = titulo
        ws["A1"].font = Font(bold=True, size=14)
        ws["A2"] = f"{empresa} · Conta {r['num']} · {br(ini)} a {br(fim)}"
        ws["A2"].font = Font(color="555555")

    wb = Workbook()
    ws = wb.active
    ws.title = "Resumo"
    topo(ws)
    linha = 4
    ws.cell(linha, 1, "Saldo").font = Font(bold=True, size=12)
    linha += 1
    cabecalho(ws, linha, ["", "Valor (R$)"])
    saldo = [(f"Saldo em {br(ini - dt.timedelta(days=1))}", r["saldo_inicial"]),
             ("Movimento do mês", r["liquido"]),
             (f"Saldo em {br(fim)}", r["saldo_final"])]
    for i, (rot, v) in enumerate(saldo):
        linha += 1
        ws.cell(linha, 1, rot)
        ws.cell(linha, 2, v).number_format = NUM
        if i == len(saldo) - 1:
            for c in (1, 2):
                ws.cell(linha, c).font, ws.cell(linha, c).fill = bold, tot_fill
    linha += 2
    ws.cell(linha, 1, "Resumo do mês").font = Font(bold=True, size=12)
    linha += 1
    cabecalho(ws, linha, ["Item", "Valor (R$)"])
    res = [(t.get("description", ""), t["valor"]) for t in r["grupos"]["outras"]]
    if r["grupos"]["rend"]:
        res.append((f"Rendimentos ({len(r['grupos']['rend'])} lançamentos)", r["soma"]["rend"]))
    if r["grupos"]["proprias"]:
        res.append((f"Entre contas próprias ({len(r['grupos']['proprias'])} lançamentos)", r["soma"]["proprias"]))
    res.append(("Movimento do mês", r["liquido"]))
    for i, (rot, v) in enumerate(res):
        linha += 1
        ws.cell(linha, 1, rot)
        ws.cell(linha, 2, v).number_format = NUM
        if i == len(res) - 1:
            for c in (1, 2):
                ws.cell(linha, c).font, ws.cell(linha, c).fill = bold, tot_fill
    ws.column_dimensions["A"].width = 60
    ws.column_dimensions["B"].width = 16

    wl = wb.create_sheet("Lançamentos")
    topo(wl)
    cabecalho(wl, 4, ["Data", "Descrição", "Valor (R$)", "Categoria"])
    for i, t in enumerate(r["txs"], 5):
        c = CAT.get(t.get("category") or "", t.get("category") or "")
        wl.cell(i, 1, t["dia"]).number_format = "DD/MM/YYYY"
        wl.cell(i, 2, t.get("description", ""))
        wl.cell(i, 3, t["valor"]).number_format = NUM
        wl.cell(i, 4, c)
        if t in r["grupos"]["outras"]:
            for col in range(1, 5):
                wl.cell(i, col).font, wl.cell(i, col).fill = bold, dest_fill
    fim_l = 4 + len(r["txs"])
    tot = fim_l + 1
    wl.cell(tot, 2, "Total do mês").font = bold
    wl.cell(tot, 3, r["liquido"]).number_format = NUM
    for col in range(1, 5):
        wl.cell(tot, col).fill = tot_fill
        wl.cell(tot, col).font = bold
    wl.freeze_panes = "A5"
    wl.auto_filter.ref = f"A4:D{fim_l}"
    for col, w in zip("ABCD", (12, 60, 16, 24)):
        wl.column_dimensions[col].width = w
    for row in wl.iter_rows(min_row=5, max_row=tot, min_col=3, max_col=3):
        for cel in row:
            cel.alignment = Alignment(horizontal="right")
    wb.properties.title = titulo
    wb.save(path)


def main(args):
    meses_arg = [a for a in args if not a.startswith("--")]
    if meses_arg:
        y, m = map(int, meses_arg[0].split("-"))
    else:
        t = dt.date.today().replace(day=1) - dt.timedelta(days=1)
        y, m = t.year, t.month
    ini = dt.date(y, m, 1)
    fim = dt.date(y, m, calendar.monthrange(y, m)[1])
    hoje = dt.date.today()
    if fim >= hoje:
        raise ConferenciaFalhou(f"o mês {y}-{m:02d} ainda não terminou")
    mes = f"{y}-{m:02d}"

    e = env()
    key = req("/auth", body={"clientId": e["PLUGGY_CLIENT_ID"], "clientSecret": e["PLUGGY_CLIENT_SECRET"]})["apiKey"]
    item = req(f"/items/{e['PLUGGY_ITEM_ID']}", key)
    upd = dt.datetime.fromisoformat(item["lastUpdatedAt"].replace("Z", "+00:00"))
    idade = dt.datetime.now(dt.timezone.utc) - upd
    if item.get("status") != "UPDATED" or idade > dt.timedelta(hours=36):
        raise ConferenciaFalhou(f"conexão do BTG não está em dia (status {item.get('status')}, "
                                f"sincronizada há {idade}). Abra o Meu Pluggy e atualize/renove a conexão.")

    ledger = json.loads(LEDGER.read_text()) if LEDGER.exists() else {}
    OUT.mkdir(exist_ok=True)
    resultados = []
    contas = [a for a in req(f"/accounts?itemId={e['PLUGGY_ITEM_ID']}", key)["results"]
              if a["number"] == e["BTG_CONTA"]]
    if len(contas) != 1:
        raise ConferenciaFalhou(f"conta {e['BTG_CONTA']} não encontrada na conexão do Meu Pluggy")
    for acc in contas:
        txs = transacoes(key, acc["id"], ini, fim)
        depois = transacoes(key, acc["id"], fim + dt.timedelta(days=1), hoje)
        resultados.append(conferir_conta(acc, txs, depois, ini, fim, ledger))

    # Só grava arquivos depois que TODAS as contas passaram na conferência.
    linhas = [f"Extrato BTG Empresas {br(ini)} a {br(fim)}", ""]
    for r in resultados:
        csv_path = OUT / f"{mes}_conta-{r['num']}.csv"
        salvar_csv(r, csv_path)
        ledger.setdefault(r["num"], {})[mes] = str(r["saldo_final"])
        linhas += [f"Conta {r['num']}",
                   f"  saldo em {br(ini - dt.timedelta(days=1))}: R$ {brl(r['saldo_inicial'], False)}",
                   f"  movimento do mês:      R$ {brl(r['liquido'])} ({len(r['txs'])} lançamentos)",
                   f"  saldo em {br(fim)}: R$ {brl(r['saldo_final'], False)}",
                   f"  conferência: {r['cadeia']}",
                   f"  arquivo: {csv_path}", ""]
    principal = resultados[0]
    pdf = OUT / f"{mes}_extrato-BTG-Empresas.pdf"
    empresa = f"{e['EMPRESA_NOME']} · CNPJ {e['EMPRESA_CNPJ']}"
    gerar_pdf(principal, ini, fim, pdf, empresa)
    xlsx = OUT / f"{mes}_extrato-BTG-Empresas.xlsx"
    gerar_xlsx(principal, ini, fim, xlsx, empresa)
    linhas.append(f"PDF (conta {principal['num']}): {pdf}")
    linhas.append(f"Excel (conta {principal['num']}): {xlsx}")
    LEDGER.write_text(json.dumps(ledger, indent=2, sort_keys=True))
    txt = "\n".join(linhas)
    (OUT / f"{mes}_resumo.txt").write_text(txt + "\n", encoding="utf-8")
    print(txt)
    return e, mes, ini, fim, [pdf, xlsx]


ENVIADOS = OUT / "enviados.json"
MESES = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()


def enviar_email(e, para, assunto, corpo, cc=(), anexos=()):
    import smtplib
    from email.message import EmailMessage
    msg = EmailMessage()
    msg["From"] = f"{e['SEU_NOME']} <{e['SEU_EMAIL']}>"
    msg["To"] = ", ".join(para)
    if cc:
        msg["Cc"] = ", ".join(cc)
    msg["Subject"] = assunto
    msg.set_content(corpo)
    tipos = {".pdf": ("application", "pdf"),
             ".xlsx": ("application", "vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    for a in anexos:
        a = Path(a)
        mt, st = tipos[a.suffix]
        msg.add_attachment(a.read_bytes(), maintype=mt, subtype=st, filename=a.name)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as smtp:
        smtp.login(e["SEU_EMAIL"], e["GMAIL_APP_PASSWORD"])
        smtp.send_message(msg)


def email_extrato(e, mes, ini, fim, arquivos, teste):
    eu = e["SEU_EMAIL"]
    empresa_assunto = e.get("EMPRESA_NOME_ASSUNTO") or e["EMPRESA_NOME"]
    assunto = f"Extrato BTG Empresas – {MESES[ini.month - 1]}/{ini.year} – {empresa_assunto}"
    corpo = (f"Olá, tudo bem?\n\n"
             f"Segue em anexo o extrato (PDF e Excel) da conta BTG Empresas (conta {e['BTG_CONTA']}) referente a "
             f"{MESES[ini.month - 1]} de {ini.year} ({ini:%d/%m} a {fim:%d/%m}), da "
             f"{e['EMPRESA_NOME']}, CNPJ {e['EMPRESA_CNPJ']}.\n\n"
             f"Qualquer dúvida, fico à disposição.\n\nAbraço,\n{e['SEU_NOME']}\n")
    if teste:
        enviar_email(e, [eu], "[TESTE] " + assunto, corpo, anexos=arquivos)
        print(f"TESTE: e-mail enviado só para {eu}.")
        return
    enviados = json.loads(ENVIADOS.read_text()) if ENVIADOS.exists() else {}
    if mes in enviados:
        print(f"{mes} já foi enviado em {enviados[mes]['em']} — não envio de novo.")
        return
    enviar_email(e, [e["EMAIL_CONTABIL"]], assunto, corpo, cc=[eu], anexos=arquivos)
    enviados[mes] = {"em": dt.datetime.now().isoformat(timespec="seconds"), "para": e["EMAIL_CONTABIL"],
                     "arquivos": [str(a) for a in arquivos]}
    ENVIADOS.write_text(json.dumps(enviados, indent=2, sort_keys=True))
    print(f"Enviado para {e['EMAIL_CONTABIL']} (cópia para {eu}).")


def avisar_falha(motivo):
    try:
        e = env()
        enviar_email(e, [e["SEU_EMAIL"]], "⚠️ Extrato BTG NÃO enviado à contabilidade",
                     "O extrato mensal do BTG Empresas não foi gerado nem enviado.\n\n"
                     f"Motivo: {motivo}\n\n"
                     "Nada foi enviado para a contabilidade. Depois de resolver, rode de novo:\n"
                     "~/extratos-btg/.venv/bin/python ~/.claude/skills/extrato-btg/scripts/extrato.py --enviar\n")
    except Exception as err2:
        print(f"Também não consegui enviar o aviso por e-mail: {err2}", file=sys.stderr)


if __name__ == "__main__":
    args = sys.argv[1:]
    enviar, teste = "--enviar" in args, "--teste" in args
    try:
        e, mes, ini, fim, arquivos = main(args)
        if enviar or teste:
            email_extrato(e, mes, ini, fim, arquivos, teste)
    except ConferenciaFalhou as err:
        print(f"ERRO — extrato NÃO gerado: {err}", file=sys.stderr)
        if enviar:
            avisar_falha(str(err))
        sys.exit(2)
    except Exception as err:
        print(f"ERRO inesperado: {err!r}", file=sys.stderr)
        if enviar:
            avisar_falha(f"erro inesperado ({type(err).__name__}: {err})")
        sys.exit(3)
