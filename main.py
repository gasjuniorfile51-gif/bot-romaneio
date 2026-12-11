import os
import re
import threading
import requests
import pandas as pd
from flask import Flask
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, ContextTypes, filters

TOKEN = os.getenv("TELEGRAM_TOKEN")

# ===== PREÇOS NOVOS =====
PRECO_1 = 1.00
PRECO_10 = 0.80
PRECO_20 = 0.70

def calcular_preco(qtd_total):
    if qtd_total >= 20:
        return PRECO_20, qtd_total * PRECO_20
    if qtd_total >= 10:
        return PRECO_10, qtd_total * PRECO_10
    return PRECO_1, qtd_total * PRECO_1

# Conta quantos romaneios cada pessoa já mandou
uso_por_usuario = {}

# ===== SITE FAKE PRO RENDER GRÁTIS =====
app_web = Flask(__name__)

@app_web.route("/")
def home():
    return "Bot de romaneio ligado!"

def rodar_site():
    port = int(os.environ.get("PORT", 10000))
    app_web.run(host="0.0.0.0", port=port)

# ===== CORREÇÃO PELO CEP (VIA CEP / MAPS GRÁTIS) =====
cache_cep = {}

def buscar_cep_oficial(cep):
    cep = str(cep).replace("-", "").replace(" ", "").strip()
    if len(cep) != 8:
        return None
    if cep in cache_cep:
        return cache_cep[cep]
    try:
        r = requests.get(f"https://viacep.com.br/ws/{cep}/json/", timeout=5)
        dados = r.json()
        if "erro" not in dados:
            oficial = {
                "logradouro": dados.get("logradouro", ""),
                "bairro": dados.get("bairro", ""),
                "cidade": dados.get("localidade", "")
            }
            cache_cep[cep] = oficial
            return oficial
    except:
        pass
    return None

def corrigir_endereco(endereco, cep):
    endereco = str(endereco).strip()
    endereco = re.sub(r"^R\s+", "Rua ", endereco)
    oficial = buscar_cep_oficial(cep)
    if oficial and oficial["logradouro"]:
        m = re.search(r",\s*(\d+)", endereco)
        numero = m.group(1) if m else ""
        partes = endereco.split(",", 2)
        complemento = ""
        if len(partes) >= 3:
            complemento = ", " + partes[2].strip()
        if numero:
            return f"{oficial['logradouro']}, {numero}{complemento}", oficial
        return oficial["logradouro"], oficial
    return endereco, oficial

# ===== BOT =====
TEXTO_START = """👋 Fala! Sou o bot que corrige seu romaneio pelo CEP oficial!

📦 Manda sua planilha Excel que eu corrijo rua, bairro e cidade de acordo com os Correios / Maps.

💰 PREÇOS - BEM BARATINHO PRA COMEÇAR:
• 1 romaneio: R$ 1,00
• A partir de 10 romaneios: R$ 0,80 cada
• A partir de 20 romaneios: R$ 0,70 cada

É só mandar a planilha que eu já corrijo e te falo o valor!
"""

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(TEXTO_START)

async def preco(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "💰 PREÇOS:\n"
        "• 1 romaneio: R$ 1,00\n"
        "• 10 ou mais: R$ 0,80 cada\n"
        "• 20 ou mais: R$ 0,70 cada\n\n"
        "Manda sua planilha que eu corrijo na hora!"
    )

async def receber_planilha(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    uso_por_usuario[user_id] = uso_por_usuario.get(user_id, 0) + 1
    qtd = uso_por_usuario[user_id]
    preco_unit, preco_total = calcular_preco(qtd)

    await update.message.reply_text(f"Recebi! Consultando os CEPs no mapa... (Esse é seu {qtd}º romaneio)")
    doc = update.message.document
    file = await doc.get_file()
    caminho_in = f"/tmp/{doc.file_name}"
    await file.download_to_drive(caminho_in)
    try:
        df = pd.read_excel(caminho_in)
        col_end = [c for c in df.columns if "Address" in str(c) or "Endereco" in str(c)][0]
        col_bairro = [c for c in df.columns if "Bairro" in str(c) or "Neighborhood" in str(c)][0]
        col_cep = [c for c in df.columns if "Zip" in str(c) or "CEP" in str(c) or "Postal" in str(c)][0]
        col_cidade = [c for c in df.columns if "City" in str(c) or "Cidade" in str(c)][0]

        for i, row in df.iterrows():
            endereco_novo, oficial = corrigir_endereco(row[col_end], row[col_cep])
            df.at[i, col_end] = endereco_novo
            if oficial:
                if oficial["bairro"]:
                    df.at[i, col_bairro] = oficial["bairro"]
                if oficial["cidade"]:
                    df.at[i, col_cidade] = oficial["cidade"]

        caminho_out = "/tmp/corrigido.xlsx"
        df.to_excel(caminho_out, index=False)
        await update.message.reply_document(document=open(caminho_out, "rb"), filename="corrigido.xlsx",
            caption=f"✅ Pronto! Corrigido pelo CEP oficial.\n\n💰 Valor desse romaneio: R$ {preco_unit:.2f}\nSeu total até agora ({qtd} romaneios): R$ {preco_total:.2f}\n\nPreços: R$1,00 / R$0,80 a partir de 10 / R$0,70 a partir de 20")
    except Exception as e:
        await update.message.reply_text(f"Deu erro: {e}")

def rodar_bot():
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("preco", preco))
    app.add_handler(MessageHandler(filters.Document.ALL, receber_planilha))
    print("Bot ligado!")
    app.run_polling()

if __name__ == "__main__":
    threading.Thread(target=rodar_site, daemon=True).start()
    rodar_bot()
