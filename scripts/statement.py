#!/usr/bin/env python3
"""Monthly BTG Empresas bank statement via Meu Pluggy (Brazilian Open Finance).

Usage: ~/extratos-btg/.venv/bin/python ~/.claude/skills/extrato-btg/scripts/statement.py [YYYY-MM] [--send | --test]
  default month: last month.
  --send  emails the accountant (Cc: you) if every check passes, and emails only
          you if anything fails.
  --test  emails only you.

Writes to ~/extratos-btg/:
  YYYY-MM_conta-<number>.csv          account transactions (only BTG_ACCOUNT from .env)
  YYYY-MM_extrato-BTG-Empresas.pdf    balance + summary + transactions
  YYYY-MM_extrato-BTG-Empresas.xlsx   same content as Excel (Resumo and Lançamentos sheets)
  YYYY-MM_resumo.txt
and records each month's closing balance in saldos.json.

All amounts use Decimal (exact cents). The script STOPS without writing
anything if any check fails:
  1. stale connection (last sync over 36 h ago, or an error status);
  2. duplicate transaction, or one outside the period;
  3. sum of the parts (yield + own-account transfers + others) differs from the total;
  4. this month's opening balance differs from last month's closing balance
     already recorded in saldos.json (this is the check that catches a missing
     transaction).
Closing balance = current balance - transactions after the month.
Opening balance = closing balance - net movement of the month.

Everything the accountant or the user reads (PDF, Excel, email, console
messages) is in Brazilian Portuguese on purpose: this tool only makes sense for
Brazilian companies.
"""
import calendar, csv, datetime as dt, json, sys, urllib.parse, urllib.request
from decimal import Decimal
from pathlib import Path

ENV_FILE = Path.home() / ".config/skills/extrato-btg/.env"
OUT = Path.home() / "extratos-btg"
LEDGER = OUT / "saldos.json"      # {account: {"YYYY-MM": closing balance}}
SENT_LOG = OUT / "enviados.json"  # months already emailed to the accountant
API = "https://api.pluggy.ai"
CENT = Decimal("0.01")
MONTHS_PT = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()

# Pluggy category -> label shown to the accountant (pt-BR)
CATEGORY_PT = {"Proceeds interests and dividends": "Rendimento", "Transfer - TED": "TED", "Transfer - PIX": "Pix",
               "Same person transfer": "Entre contas próprias", "Services": "Serviços"}
YIELD, OWN_TRANSFER = "Rendimento", "Entre contas próprias"


class CheckFailed(Exception):
    pass


def load_env():
    d = {}
    for line in ENV_FILE.read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            d[k.strip()] = v.strip()
    return d


def api(path, key=None, body=None):
    h = {"Content-Type": "application/json", "Accept": "application/json"}
    if key:
        h["X-API-KEY"] = key
    r = urllib.request.Request(API + path, data=json.dumps(body).encode() if body else None, headers=h)
    with urllib.request.urlopen(r, timeout=60) as f:
        return json.load(f)


def money(x):
    # str() avoids float artifacts when converting to Decimal
    return Decimal(str(x)).quantize(CENT)


def fetch_transactions(key, account_id, start, end):
    out, cursor = [], None
    while True:
        p = {"accountId": account_id, "dateFrom": start.isoformat(), "dateTo": end.isoformat()}
        if cursor:
            p["cursor"] = cursor
        r = api("/v2/transactions?" + urllib.parse.urlencode(p), key)
        out += r["results"]
        nxt = r.get("next")
        if not nxt:
            break
        if nxt.startswith(("http", "/")):
            cursor = urllib.parse.parse_qs(urllib.parse.urlparse(nxt).query).get("cursor", [None])[0]
            if not cursor:
                raise CheckFailed(f"paginação inesperada: {nxt}")
        else:
            cursor = nxt
    for t in out:
        t["value"] = money(t["amount"])
        t["day"] = dt.date.fromisoformat(t["date"][:10])
    return sorted(out, key=lambda t: (t["date"], t["id"]))


def brl(v, signed=True):
    """Brazilian currency format: 1.234,56 (with +/− sign by default)."""
    s = f"{abs(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return (("+" if v >= 0 else "−") if signed else ("−" if v < 0 else "")) + s


def br_date(d):
    return d.strftime("%d/%m/%Y")


def category_pt(t):
    return CATEGORY_PT.get(t.get("category") or "", t.get("category") or "")


def check_account(acc, txs, later, start, end, ledger):
    num = acc["number"]
    ids = [t["id"] for t in txs]
    if len(ids) != len(set(ids)):
        raise CheckFailed(f"conta {num}: lançamento duplicado")
    outside = [t for t in txs if not start <= t["day"] <= end]
    if outside:
        raise CheckFailed(f"conta {num}: {len(outside)} lançamento(s) fora de {br_date(start)}–{br_date(end)}")
    if any(t["day"] <= end for t in later):
        raise CheckFailed(f"conta {num}: lançamento do período veio na busca posterior")

    groups = {"yield": [], "own": [], "other": []}
    for t in txs:
        c = category_pt(t)
        g = "yield" if c == YIELD else "own" if c == OWN_TRANSFER else "other"
        groups[g].append(t)
    sums = {g: sum((t["value"] for t in v), Decimal(0)) for g, v in groups.items()}
    net = sum((t["value"] for t in txs), Decimal(0))
    if sums["yield"] + sums["own"] + sums["other"] != net:
        raise CheckFailed(f"conta {num}: soma das partes ≠ total")

    current = money(acc["balance"])
    closing = current - sum((t["value"] for t in later), Decimal(0))
    opening = closing - net

    prev = (start - dt.timedelta(days=1)).strftime("%Y-%m")
    ref = ledger.get(num, {}).get(prev)
    if ref is not None:
        if Decimal(ref) != opening:
            raise CheckFailed(
                f"conta {num}: saldo inicial calculado R$ {brl(opening, False)} ≠ saldo final de {prev} "
                f"registrado R$ {brl(Decimal(ref), False)} (diferença R$ {brl(opening - Decimal(ref))}). "
                "Provável lançamento faltando ou alterado.")
        chain = f"confere com o saldo final de {prev} já registrado"
    else:
        chain = f"sem registro de {prev} para comparar: confira uma vez no app do BTG"
    return dict(num=num, txs=txs, groups=groups, sums=sums, net=net, current=current,
                closing=closing, opening=opening, chain=chain)


def summary_rows(r):
    """Rows of the 'Resumo do mês' table, shared by the PDF and the Excel file."""
    rows = [(t.get("description", ""), t["value"]) for t in r["groups"]["other"]]
    if r["groups"]["yield"]:
        rows.append((f"Rendimentos ({len(r['groups']['yield'])} lançamentos)", r["sums"]["yield"]))
    if r["groups"]["own"]:
        rows.append((f"Entre contas próprias ({len(r['groups']['own'])} lançamentos)", r["sums"]["own"]))
    rows.append(("Movimento do mês", r["net"]))
    return rows


def balance_rows(r, start, end):
    return [(f"Saldo em {br_date(start - dt.timedelta(days=1))}", r["opening"]),
            ("Movimento do mês", r["net"]),
            (f"Saldo em {br_date(end)}", r["closing"])]


def doc_title(start):
    return f"Extrato BTG Empresas — {MONTHS_PT[start.month - 1]}/{start.year}"


def write_csv(r, path):
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["data", "descricao", "valor", "tipo", "categoria"])
        for t in r["txs"]:
            w.writerow([t["day"].isoformat(), t.get("description", ""), str(t["value"]).replace(".", ","),
                        t.get("type", ""), t.get("category") or ""])


def write_pdf(r, start, end, path, company):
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
    title = doc_title(start)

    def table(rows, widths):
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
    bal = balance_rows(r, start, end)
    story = [Paragraph(title, h1),
             Paragraph(f"{company} · Conta {r['num']} · {br_date(start)} a {br_date(end)}", sub), Spacer(1, 8),
             Paragraph("Saldo", h2),
             table([["", "Valor (R$)"],
                    [bal[0][0], brl(bal[0][1], False)],
                    [bal[1][0], brl(bal[1][1])],
                    [bal[2][0], brl(bal[2][1], False)]], W),
             Paragraph("Resumo do mês", h2),
             table([["Item", "Valor (R$)"]] + [[label, brl(v)] for label, v in summary_rows(r)], W),
             Paragraph(f"Lançamentos ({len(r['txs'])})", h2)]

    rows = [["Data", "Descrição", "Valor (R$)", "Categoria"]]
    highlight = []
    for i, t in enumerate(r["txs"], 1):
        rows.append([t["day"].strftime("%d/%m"), t.get("description", ""), brl(t["value"]), category_pt(t)])
        if t in r["groups"]["other"]:
            highlight.append(i)
    t2 = Table(rows, colWidths=[16 * mm, 82 * mm, 28 * mm, 48 * mm], repeatRows=1)
    style = [("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8.5), ("FONT", (0, 1), (-1, -1), "Helvetica", 8.5),
             ("ALIGN", (2, 0), (2, -1), "RIGHT"), ("BACKGROUND", (0, 0), (-1, 0), navy),
             ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
             ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#d0d4dc")),
             ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 3)]
    for i in highlight:
        style += [("FONT", (0, i), (-1, i), "Helvetica-Bold", 8.5),
                  ("BACKGROUND", (0, i), (-1, i), colors.HexColor("#fff6dd"))]
    t2.setStyle(TableStyle(style))
    story += [t2, Spacer(1, 6),
              Paragraph(f"Fonte: Open Finance via Meu Pluggy · gerado em {br_date(dt.date.today())}", note)]
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                      bottomMargin=16 * mm, title=title).build(story)


def write_xlsx(r, start, end, path, company):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    title = doc_title(start)
    NUM = '#,##0.00;-#,##0.00'
    head_font, head_fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F2A44")
    total_fill, hl_fill = PatternFill("solid", fgColor="EEF1F6"), PatternFill("solid", fgColor="FFF6DD")
    bold = Font(bold=True)

    def header(ws, row, names):
        for c, n in enumerate(names, 1):
            cell = ws.cell(row, c, n)
            cell.font, cell.fill = head_font, head_fill

    def top(ws):
        ws["A1"] = title
        ws["A1"].font = Font(bold=True, size=14)
        ws["A2"] = f"{company} · Conta {r['num']} · {br_date(start)} a {br_date(end)}"
        ws["A2"].font = Font(color="555555")

    def block(ws, row, heading, cols, items):
        ws.cell(row, 1, heading).font = Font(bold=True, size=12)
        row += 1
        header(ws, row, cols)
        for i, (label, v) in enumerate(items):
            row += 1
            ws.cell(row, 1, label)
            ws.cell(row, 2, v).number_format = NUM
            if i == len(items) - 1:
                for c in (1, 2):
                    ws.cell(row, c).font, ws.cell(row, c).fill = bold, total_fill
        return row

    wb = Workbook()
    ws = wb.active
    ws.title = "Resumo"
    top(ws)
    row = block(ws, 4, "Saldo", ["", "Valor (R$)"], balance_rows(r, start, end))
    block(ws, row + 2, "Resumo do mês", ["Item", "Valor (R$)"], summary_rows(r))
    ws.column_dimensions["A"].width = 60
    ws.column_dimensions["B"].width = 16

    wl = wb.create_sheet("Lançamentos")
    top(wl)
    header(wl, 4, ["Data", "Descrição", "Valor (R$)", "Categoria"])
    for i, t in enumerate(r["txs"], 5):
        wl.cell(i, 1, t["day"]).number_format = "DD/MM/YYYY"
        wl.cell(i, 2, t.get("description", ""))
        wl.cell(i, 3, t["value"]).number_format = NUM
        wl.cell(i, 4, category_pt(t))
        if t in r["groups"]["other"]:
            for col in range(1, 5):
                wl.cell(i, col).font, wl.cell(i, col).fill = bold, hl_fill
    last = 4 + len(r["txs"])
    total = last + 1
    wl.cell(total, 2, "Total do mês")
    wl.cell(total, 3, r["net"]).number_format = NUM
    for col in range(1, 5):
        wl.cell(total, col).fill = total_fill
        wl.cell(total, col).font = bold
    wl.freeze_panes = "A5"
    wl.auto_filter.ref = f"A4:D{last}"
    for col, w in zip("ABCD", (12, 60, 16, 24)):
        wl.column_dimensions[col].width = w
    for cells in wl.iter_rows(min_row=5, max_row=total, min_col=3, max_col=3):
        for cell in cells:
            cell.alignment = Alignment(horizontal="right")
    wb.properties.title = title
    wb.save(path)


def main(args):
    month_args = [a for a in args if not a.startswith("--")]
    if month_args:
        y, m = map(int, month_args[0].split("-"))
    else:
        t = dt.date.today().replace(day=1) - dt.timedelta(days=1)
        y, m = t.year, t.month
    start = dt.date(y, m, 1)
    end = dt.date(y, m, calendar.monthrange(y, m)[1])
    today = dt.date.today()
    if end >= today:
        raise CheckFailed(f"o mês {y}-{m:02d} ainda não terminou")
    month = f"{y}-{m:02d}"

    e = load_env()
    key = api("/auth", body={"clientId": e["PLUGGY_CLIENT_ID"], "clientSecret": e["PLUGGY_CLIENT_SECRET"]})["apiKey"]
    item = api(f"/items/{e['PLUGGY_ITEM_ID']}", key)
    updated = dt.datetime.fromisoformat(item["lastUpdatedAt"].replace("Z", "+00:00"))
    age = dt.datetime.now(dt.timezone.utc) - updated
    if item.get("status") != "UPDATED" or age > dt.timedelta(hours=36):
        raise CheckFailed(f"conexão do BTG não está em dia (status {item.get('status')}, "
                          f"sincronizada há {age}). Abra o Meu Pluggy e atualize/renove a conexão.")

    ledger = json.loads(LEDGER.read_text()) if LEDGER.exists() else {}
    OUT.mkdir(exist_ok=True)
    accounts = [a for a in api(f"/accounts?itemId={e['PLUGGY_ITEM_ID']}", key)["results"]
                if a["number"] == e["BTG_ACCOUNT"]]
    if len(accounts) != 1:
        raise CheckFailed(f"conta {e['BTG_ACCOUNT']} não encontrada na conexão do Meu Pluggy")
    acc = accounts[0]
    txs = fetch_transactions(key, acc["id"], start, end)
    later = fetch_transactions(key, acc["id"], end + dt.timedelta(days=1), today)
    r = check_account(acc, txs, later, start, end, ledger)

    # Files are written only after every check has passed.
    csv_path = OUT / f"{month}_conta-{r['num']}.csv"
    write_csv(r, csv_path)
    ledger.setdefault(r["num"], {})[month] = str(r["closing"])
    company = f"{e['COMPANY_NAME']} · CNPJ {e['COMPANY_CNPJ']}"
    pdf = OUT / f"{month}_extrato-BTG-Empresas.pdf"
    write_pdf(r, start, end, pdf, company)
    xlsx = OUT / f"{month}_extrato-BTG-Empresas.xlsx"
    write_xlsx(r, start, end, xlsx, company)
    LEDGER.write_text(json.dumps(ledger, indent=2, sort_keys=True))

    lines = [f"Extrato BTG Empresas {br_date(start)} a {br_date(end)}", "",
             f"Conta {r['num']}",
             f"  saldo em {br_date(start - dt.timedelta(days=1))}: R$ {brl(r['opening'], False)}",
             f"  movimento do mês:      R$ {brl(r['net'])} ({len(r['txs'])} lançamentos)",
             f"  saldo em {br_date(end)}: R$ {brl(r['closing'], False)}",
             f"  conferência: {r['chain']}",
             f"  arquivo: {csv_path}", "",
             f"PDF (conta {r['num']}): {pdf}",
             f"Excel (conta {r['num']}): {xlsx}"]
    text = "\n".join(lines)
    (OUT / f"{month}_resumo.txt").write_text(text + "\n", encoding="utf-8")
    print(text)
    return e, month, start, end, [pdf, xlsx]


def send_email(e, to, subject, body, cc=(), attachments=()):
    import smtplib
    from email.message import EmailMessage
    msg = EmailMessage()
    msg["From"] = f"{e['YOUR_NAME']} <{e['YOUR_EMAIL']}>"
    msg["To"] = ", ".join(to)
    if cc:
        msg["Cc"] = ", ".join(cc)
    msg["Subject"] = subject
    msg.set_content(body)
    mime = {".pdf": ("application", "pdf"),
            ".xlsx": ("application", "vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    for a in attachments:
        a = Path(a)
        maintype, subtype = mime[a.suffix]
        msg.add_attachment(a.read_bytes(), maintype=maintype, subtype=subtype, filename=a.name)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as smtp:
        smtp.login(e["YOUR_EMAIL"], e["GMAIL_APP_PASSWORD"])
        smtp.send_message(msg)


def statement_email(e, start, end):
    """Subject and body of the email to the accountant (pt-BR)."""
    company_subject = e.get("COMPANY_NAME_SUBJECT") or e["COMPANY_NAME"]
    month_pt = MONTHS_PT[start.month - 1]
    subject = f"Extrato BTG Empresas – {month_pt}/{start.year} – {company_subject}"
    body = (f"Olá, tudo bem?\n\n"
            f"Segue em anexo o extrato (PDF e Excel) da conta BTG Empresas (conta {e['BTG_ACCOUNT']}) referente a "
            f"{month_pt} de {start.year} ({start:%d/%m} a {end:%d/%m}), da "
            f"{e['COMPANY_NAME']}, CNPJ {e['COMPANY_CNPJ']}.\n\n"
            f"Qualquer dúvida, fico à disposição.\n\nAbraço,\n{e['YOUR_NAME']}\n")
    return subject, body


def deliver(e, month, start, end, files, test):
    me = e["YOUR_EMAIL"]
    subject, body = statement_email(e, start, end)
    if test:
        send_email(e, [me], "[TESTE] " + subject, body, attachments=files)
        print(f"TESTE: e-mail enviado só para {me}.")
        return
    sent = json.loads(SENT_LOG.read_text()) if SENT_LOG.exists() else {}
    if month in sent:
        when = sent[month].get("sent_at") or sent[month].get("em")
        print(f"{month} já foi enviado em {when} — não envio de novo.")
        return
    send_email(e, [e["ACCOUNTANT_EMAIL"]], subject, body, cc=[me], attachments=files)
    sent[month] = {"sent_at": dt.datetime.now().isoformat(timespec="seconds"), "to": e["ACCOUNTANT_EMAIL"],
                   "files": [str(f) for f in files]}
    SENT_LOG.write_text(json.dumps(sent, indent=2, sort_keys=True))
    print(f"Enviado para {e['ACCOUNTANT_EMAIL']} (cópia para {me}).")


def notify_failure(reason):
    try:
        e = load_env()
        send_email(e, [e["YOUR_EMAIL"]], "⚠️ Extrato BTG NÃO enviado à contabilidade",
                   "O extrato mensal do BTG Empresas não foi gerado nem enviado.\n\n"
                   f"Motivo: {reason}\n\n"
                   "Nada foi enviado para a contabilidade. Depois de resolver, rode de novo:\n"
                   "~/extratos-btg/.venv/bin/python ~/.claude/skills/extrato-btg/scripts/statement.py --send\n")
    except Exception as err2:
        print(f"Também não consegui enviar o aviso por e-mail: {err2}", file=sys.stderr)


if __name__ == "__main__":
    args = sys.argv[1:]
    send, test = "--send" in args, "--test" in args
    try:
        e, month, start, end, files = main(args)
        if send or test:
            deliver(e, month, start, end, files, test)
    except CheckFailed as err:
        print(f"ERRO — extrato NÃO gerado: {err}", file=sys.stderr)
        if send:
            notify_failure(str(err))
        sys.exit(2)
    except Exception as err:
        print(f"ERRO inesperado: {err!r}", file=sys.stderr)
        if send:
            notify_failure(f"erro inesperado ({type(err).__name__}: {err})")
        sys.exit(3)
