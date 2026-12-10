import os
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
import pandas as pd
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

# --- PORTINHA FAKE PRO RENDER ---
def manter_acordado():
    port = int(os.environ.get("PORT", 10000))
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Bot ligado!")
        def log_message(self, *a):
            pass
    HTTPServer(("0.0.0.0", port), H).serve_forever()
threading.Thread(target=manter_acordado, daemon=True).start()

TOKEN = os.environ.get("TELEGRAM_TOKEN")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))

COLUNAS = ['Qtd. Pacotes', 'N° dos Pacotes', 'Address line 1', 'Address line 2', 'Complemento', 'Neighborhood', 'City', 'Zipcode/Postal code']

ARQUIVO_CREDITOS = "creditos.json"

def carregar_creditos():
    try:
        with open(ARQUIVO_CREDITOS, "r") as f:
            return json.load(f)
    except:
        return {}

def salvar_creditos():
    with open(ARQUIVO_CREDITOS, "w") as f:
        json.dump(creditos, f)

creditos = carregar_creditos()

def preco_compra(qtd):
    if qtd >= 20:
        return qtd * 1.00
    elif qtd >= 10:
        return qtd * 1.20
    else:
        return qtd * 1.50

def formatar_reais(v):
    return f"R$ {v:.2f}".replace('.', ',')

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    # --- 3 PRIMEIROS GRÁTIS ---
    if user_id not in creditos:
        creditos[user_id] = 3
        salvar_creditos()
        await update.message.reply_text(
            "Bem-vindo! 🎉\n\n"
            "Você ganhou 3 créditos GRÁTIS pra testar!\n"
            "Cada Excel que você mandar gasta 1 crédito.\n\n"
            "Manda seu primeiro Excel aqui pra ver como funciona."
        )
        return
    saldo = creditos.get(user_id, 0)
    await update.message.reply_text(
        f"Fala! Manda o Excel do romaneio que eu corrijo.\n\n"
        f"Seu saldo: {saldo} crédito(s)\n"
        f"Cada Excel gasta 1 crédito.\n\n"
        f"Preço pra comprar:\n"
        f"1 crédito = R$ 1,50\n"
        f"10 créditos = R$ 12,00\n"
        f"20 créditos = R$ 20,00\n\n"
        f"Manda /saldo pra ver seu saldo."
    )

async def meuid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"Seu ID é: {update.effective_user.id}\nManda esse número pro Getulio.")

async def saldo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    s = creditos.get(user_id, 0)
    await update.message.reply_text(f"Você tem {s} crédito(s).")

async def adicionar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("Só o Getulio pode adicionar crédito.")
        return
    if len(context.args) < 2:
        await update.message.reply_text("Usa assim: /adicionar ID QUANTIDADE\nExemplo: /adicionar 123456 10")
        return
    try:
        alvo = context.args[0]
        qtd = int(context.args[1])
        creditos[alvo] = creditos.get(alvo, 0) + qtd
        salvar_creditos()
        await update.message.reply_text(
            f"Adicionado! Pessoa {alvo} agora tem {creditos[alvo]} crédito(s).\n"
            f"Valor da compra: {formatar_reais(preco_compra(qtd))}"
        )
    except:
        await update.message.reply_text("Deu erro. Usa: /adicionar ID QUANTIDADE")

def limpar_texto(v):
    if v is None or str(v).lower() in ['nan', 'none', '']:
        return None
    return str(v).strip()

def corrigir_planilha(df):
    df.columns = [str(c).strip() for c in df.columns]
    mapa = {c.lower(): c for c in df.columns}
    def pegar(*nomes):
        for n in nomes:
            if n.lower() in mapa:
                return df[mapa[n.lower()]]
        return pd.Series([None]*len(df))
    dados = pd.DataFrame({
        'Address line 1': pegar('Address line 1', 'endereco', 'endereço', 'rua', 'logradouro'),
        'Address line 2': pegar('Address line 2', 'numero', 'número', 'nº', 'num'),
        'Complemento': pegar('Complemento', 'complemento'),
        'Neighborhood': pegar('Neighborhood', 'bairro'),
        'City': pegar('City', 'cidade'),
        'Zipcode/Postal code': pegar('Zipcode/Postal code', 'cep', 'zipcode', 'zip'),
        'pacote': pegar('N° dos Pacotes', 'pacote', 'numero pacote', 'nº pacote', 'n pacotes'),
    })
    for c in dados.columns:
        dados[c] = dados[c].apply(limpar_texto)
    dados = dados.dropna(how='all')
    dados['City'] = dados['City'].fillna('Londrina')
    dados['Zipcode/Postal code'] = dados['Zipcode/Postal code'].astype(str).str.replace(r'[^0-9]', '', regex=True).apply(
        lambda x: f"{x[:5]}-{x[5:8]}" if len(x) == 8 else x
    )
    chaves = ['Address line 1', 'Address line 2', 'Complemento', 'Neighborhood', 'City', 'Zipcode/Postal code']
    linhas = []
    for _, grupo in dados.groupby(chaves, dropna=False):
        nums = []
        for v in grupo['pacote'].dropna():
            for p in str(v).replace('-', ',').split(','):
                p = p.strip()
                if p and p.lower() not in ['-', 'nan']:
                    nums.append(p)
        vistos = []
        for n in nums:
            if n not in vistos:
                vistos.append(n)
        qtd = len(vistos) if vistos else len(grupo)
        numeros = ', '.join(vistos) if vistos else '-'
        primeira = grupo.iloc[0]
        linhas.append({
            'Qtd. Pacotes': qtd, 'N° dos Pacotes': numeros,
            'Address line 1': primeira['Address line 1'],
            'Address line 2': primeira['Address line 2'],
            'Complemento': primeira['Complemento'],
            'Neighborhood': primeira['Neighborhood'],
            'City': primeira['City'],
            'Zipcode/Postal code': primeira['Zipcode/Postal code'],
        })
    return pd.DataFrame(linhas, columns=COLUNAS)

async def receber_excel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.document:
        return
    user_id = str(update.effective_user.id)
    saldo_atual = creditos.get(user_id, 0)
    if saldo_atual <= 0:
        await update.message.reply_text(
            "Você está sem crédito! ❌\n\n"
            "Fala com o Getulio pra comprar:\n"
            "1 crédito = R$ 1,50\n10 créditos = R$ 12,00\n20 créditos = R$ 20,00\n\n"
            "Manda /meuid e manda seu ID pra ele."
        )
        return
    nome = update.message.document.file_name.lower()
    if not nome.endswith(('.xlsx', '.xls')):
        await update.message.reply_text("Manda um Excel (.xlsx) por favor.")
        return
    await update.message.reply_text(f"Recebi! Você tem {saldo_atual} crédito(s), vou gastar 1 e corrigir...")
    try:
        arquivo = await update.message.document.get_file()
        dados = await arquivo.download_as_bytearray()
        df = pd.read_excel(BytesIO(dados))
        df_corrigido = corrigir_planilha(df)
        saida = BytesIO()
        df_corrigido.to_excel(saida, index=False)
        saida.seek(0)
        creditos[user_id] = saldo_atual - 1
        salvar_creditos()
        await update.message.reply_document(
            document=saida,
            filename="corrigido.xlsx",
            caption=f"Pronto! 1 romaneio corrigido.\nGastou 1 crédito. Restam {creditos[user_id]} crédito(s)."
        )
        if creditos[user_id] == 0:
            await update.message.reply_text("Seus créditos acabaram! Fala com o Getulio pra comprar mais.")
    except Exception as e:
        await update.message.reply_text(f"Deu erro: {e}")

def main():
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("saldo", saldo))
    app.add_handler(CommandHandler("meuid", meuid))
    app.add_handler(CommandHandler("adicionar", adicionar))
    app.add_handler(MessageHandler(filters.Document.ALL, receber_excel))
    print("Bot ligado!")
    app.run_polling()

if __name__ == "__main__":
    main()
