import os, re, io, requests, threading, unicodedata, asyncio
from flask import Flask, request, jsonify
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters
from supabase import create_client
import pandas as pd

TOKEN = os.getenv("TELEGRAM_TOKEN")
MP_TOKEN = os.getenv("MP_ACCESS_TOKEN")
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
supabase = create_client(SUPABASE_URL, SUPABASE_KEY)
app_web = Flask(__name__)

# ===== PREÇOS TRAVADOS - PACOTE DE CRÉDITOS =====
PACOTES = {
    "p1":  {"nome": "1 crédito",  "valor": 1.00,  "creditos": 1},
    "p10": {"nome": "10 créditos", "valor": 8.00,  "creditos": 10},
    "p20": {"nome": "20 créditos", "valor": 14.00, "creditos": 20},
}

# ===== SITE FAKE PRO RENDER - JÁ TINHA, MANTIDO =====
@app_web.route("/")
def home():
    return "Bot de romaneio ligado! ✅", 200

@app_web.route("/health")
def health():
    return jsonify({"status": "online"}), 200

def rodar_site():
    port = int(os.environ.get("PORT", 10000))
    app_web.run(host="0.0.0.0", port=port)

# ===== SUPABASE - 3 GRÁTIS =====
def get_user(user):
    r = supabase.table("usuarios").select("*").eq("telegram_id", user.id).execute()
    if r.data:
        return r.data[0]
    supabase.table("usuarios").insert({"telegram_id": user.id, "nome": user.first_name, "creditos": 3}).execute()
    return {"telegram_id": user.id, "nome": user.first_name, "creditos": 3}

def gastar_credito(user):
    u = get_user(user)
    if u["creditos"] <= 0:
        return False
    supabase.table("usuarios").update({"creditos": u["creditos"]-1}).eq("telegram_id", user.id).execute()
    return True

# ===== CEP OFICIAL - JÁ TINHA, MANTIDO + CACHE =====
cache_cep = {}
def buscar_cep_oficial(cep):
    cep = re.sub(r'\D', '', str(cep or ''))
    if len(cep) != 8:
        return None
    if cep in cache_cep:
        return cache_cep[cep]
    try:
        r = requests.get(f"https://viacep.com.br/ws/{cep}/json/", timeout=5)
        dados = r.json()
        if "erro" in dados:
            return None
        oficial = {"logradouro": dados.get("logradouro",""), "bairro": dados.get("bairro",""), "cidade": dados.get("localidade","")}
        cache_cep[cep] = oficial
        return oficial
    except:
        return None

def normalizar(txt):
    if not txt: return ""
    txt = str(txt).upper()
    txt = ''.join(c for c in unicodedata.normalize('NFD', txt) if unicodedata.category(c) != 'Mn')
    txt = re.sub(r'\s+', ' ', txt).strip()
    txt = re.sub(r'\bR\b\.?', 'RUA', txt)
    txt = re.sub(r'\bAV\b\.?', 'AVENIDA', txt)
    return txt

def separar_endereco(endereco):
    partes = [p.strip() for p in str(endereco).split(",")]
    rua = partes[0] if len(partes) > 0 else ""
    resto = ", ".join(partes[1:]) if len(partes) > 1 else ""
    m = re.search(r'(\d+)', resto)
    numero = m.group(1) if m else ""
    compl = resto[m.end():].strip(" ,-") if m else ""
    if re.search(r'apto|apartamento|\bap\b|bloco|\bbl\b|torre', resto, re.IGNORECASE):
        compl = "Chamar no interfone ou deixar na portaria"
    return rua, numero, compl

def corrigir_planilha(df):
    col_end = next((c for c in df.columns if "Address" in str(c) or "Destination" in str(c)), df.columns[4])
    col_seq = "Sequence" if "Sequence" in df.columns else df.columns[1]
    col_bairro = "Bairro" if "Bairro" in df.columns else df.columns[5]
    col_cidade = "City" if "City" in df.columns else df.columns[6]
    col_cep = "Zipcode/Postal code" if "Zipcode/Postal code" in df.columns else df.columns[7]

    grupos = {}
    for _, row in df.iterrows():
        rua, numero, compl = separar_endereco(row[col_end])
        cep = str(row[col_cep]).strip()
        oficial = buscar_cep_oficial(cep)
        if oficial and oficial.get("logradouro"):
            rua = oficial["logradouro"]
            bairro_of = oficial["bairro"]
            cidade_of = oficial["cidade"]
        else:
            bairro_of = row[col_bairro]
            cidade_of = row[col_cidade]
        chave = f"{normalizar(rua)}|{re.sub(r'\\D','',str(numero))}|{cep}"
        if chave not in grupos:
            grupos[chave] = {"Qtd. Pacotes": 0, "N° dos Pacotes": [], "Address line 1": rua, "Address line 2": numero, "Complemento": compl, "Neighborhood": bairro_of, "City": cidade_of, "Zipcode/Postal code": cep}
        grupos[chave]["Qtd. Pacotes"] += 1
        grupos[chave]["N° dos Pacotes"].append(str(row[col_seq]))
        if compl and compl not in grupos[chave]["Complemento"]:
            grupos[chave]["Complemento"] += f" | {compl}"
    for g in grupos.values():
        g["N° dos Pacotes"] = ", ".join(g["N° dos Pacotes"])
    return pd.DataFrame(list(grupos.values()))

# ===== BOT =====
TEXTO_START = "👋 Fala! Sou o bot que corrige seu romaneio pelo CEP oficial!\n\nManda sua planilha Excel que eu corrijo rua, bairro e cidade de acordo com os Correios / Maps.\n\n💰 PREÇOS:\n• 1 romaneio: R$ 1,00\n• 10 créditos: R$ 8,00\n• 20 créditos: R$ 14,00\n\nVocê ganha 3 grátis pra testar.\n\nÉ só mandar a planilha que eu já corrijo e te falo o valor!"

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = get_user(update.effective_user)
    kb = [[InlineKeyboardButton("💳 Comprar créditos", callback_data="comprar")]]
    await update.message.reply_text(f"{TEXTO_START}\n\nVocê tem *{u['creditos']} créditos*.", parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(kb))

async def comprar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    kb = [[InlineKeyboardButton(f"{v['nome']} - R$ {v['valor']:.2f}", callback_data=f"pix_{k}")] for k, v in PACOTES.items()]
    await q.edit_message_text("Escolha o pacote:", reply_markup=InlineKeyboardMarkup(kb))

async def gerar_pix(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    pacote = PACOTES[q.data.replace("pix_", "")]
    resp = requests.post("https://api.mercadopago.com/v1/payments",
        headers={"Authorization": f"Bearer {MP_TOKEN}", "Content-Type": "application/json"},
        json={"transaction_amount": pacote["valor"], "payment_method_id": "pix", "payer": {"email": "cliente@teste.com"}, "external_reference": f"{q.from_user.id}_{q.data.replace('pix_','')}", "notification_url": "https://bot-romaneio.onrender.com/webhook-mercadopago"})
    data = resp.json()
    if "id" not in data:
        await q.edit_message_text("Erro ao gerar Pix. Tenta de novo.")
        return
    copia = data.get("point_of_interaction", {}).get("transaction_data", {}).get("qr_code", "")
    supabase.table("pagamentos").insert({"id": str(data["id"]), "telegram_id": q.from_user.id, "pacote": q.data.replace("pix_",""), "valor": pacote["valor"], "creditos": pacote["creditos"], "status": "pending"}).execute()
    await q.edit_message_text(f"Pix de *R$ {pacote['valor']:.2f}* - {pacote['nome']}\n\nCopia e cola:\n\n`{copia}`\n\nPagou, cai sozinho.", parse_mode="Markdown")

async def receber_planilha(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not gastar_credito(update.effective_user):
        kb = [[InlineKeyboardButton("💳 Comprar créditos", callback_data="comprar")]]
        await update.message.reply_text("Você ficou sem créditos 😢\nCompra aqui:", reply_markup=InlineKeyboardMarkup(kb))
        return
    await update.message.reply_text("Recebi! Consultando os CEPs no mapa... Esse é seu 1º romaneio!")
    try:
        doc = update.message.document
        f = await context.bot.get_file(doc.file_id)
        bio = io.BytesIO()
        await f.download_to_memory(bio)
        bio.seek(0)
        df = pd.read_excel(bio)
        antes = len(df)
        df2 = corrigir_planilha(df)
        out = io.BytesIO()
        df2.to_excel(out, index=False)
        out.seek(0)
        u = get_user(update.effective_user)
        await update.message.reply_document(document=out, filename="romaneio_corrigido.xlsx", caption=f"Prontinho! ✅\n\nAntes: {antes} pacotes\nDepois: {len(df2)} paradas\n\nJuntei quem é do mesmo endereço.\n\nVocê ainda tem {u['creditos']} créditos.")
    except Exception as e:
        await update.message.reply_text(f"Deu erro: {e}")

@app_web.route("/webhook-mercadopago", methods=["POST"])
def webhook():
    data = request.json or {}
    try:
        pid = str(data.get("data", {}).get("id") or "")
        if pid:
            pag = requests.get(f"https://api.mercadopago.com/v1/payments/{pid}", headers={"Authorization": f"Bearer {MP_TOKEN}"}).json()
            if pag.get("status") == "approved":
                uid, pkey = pag.get("external_reference","").split("_")
                pacote = PACOTES.get(pkey)
                u = supabase.table("usuarios").select("*").eq("telegram_id", int(uid)).execute().data[0]
                supabase.table("usuarios").update({"creditos": u["creditos"]+pacote["creditos"]}).eq("telegram_id", int(uid)).execute()
                supabase.table("pagamentos").update({"status": "approved"}).eq("id", pid).execute()
                requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", json={"chat_id": int(uid), "text": f"Pagamento aprovado! ✅\n+{pacote['creditos']} créditos."})
    except Exception as e:
        print(e)
    return jsonify({"ok": True})

def rodar_bot():
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(comprar, pattern="^comprar$"))
    app.add_handler(CallbackQueryHandler(gerar_pix, pattern="^pix_"))
    app.add_handler(MessageHandler(filters.Document.ALL, receber_planilha))
    print("Bot ligado!")
    asyncio.set_event_loop(asyncio.new_event_loop())
    app.run_polling()

if __name__ == "__main__":
    threading.Thread(target=rodar_site, daemon=True).start()
    rodar_bot()

# teste deploy
