import pandas as pd
from telegram import Update
from telegram.ext import Application, MessageHandler, filters, ContextTypes
import io

# COLOCA SEU TOKEN AQUI ENTRE AS ASPAS
TOKEN = "9079838145:AAHAOyvFBK7zQ6LVT2Rate6VtXyC9kFOuDw"

# Controle de quem já usou grátis
uso_gratis = {}
creditos = {}

async def corrigir(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    
    # Pega quantas vezes a pessoa já usou
    vezes = uso_gratis.get(user_id, 0)
    tem_credito = creditos.get(user_id, 0)

    # Se já usou 2 grátis e não tem crédito, trava e cobra
    if vezes >= 2 and tem_credito <= 0:
        await update.message.reply_text(
            "Acabou seu teste grátis! ✅\n\n"
            "Pra continuar corrigindo:\n"
            "1 romaneio = R$ 1,50\n"
            "10 romaneios = R$ 12,00\n\n"
            "Paga no Pix e manda o comprovante aqui que eu libero na hora."
        )
        return

    # Se tem crédito, gasta 1
    if vezes >= 2:
        creditos[user_id] = tem_credito - 1

    # Se ainda é grátis, conta 1 uso
    if vezes < 3:
        uso_gratis[user_id] = vezes + 1

    doc = update.message.document
    file = await doc.get_file()
    dados = await file.download_as_bytearray()
    df = pd.read_excel(io.BytesIO(dados))

    def quebrar(end):
        partes = [p.strip() for p in str(end).split(',')]
        while len(partes) < 3:
            partes.append('')
        return partes[0], partes[1], ','.join(partes[2:])

    df[['A1','A2','Comp']] = df['Destination Address'].apply(lambda x: pd.Series(quebrar(x)))

    g = df.groupby(['A1','A2','Comp','Bairro','City','Zipcode/Postal code'], as_index=False).agg({
        'Sequence': lambda x: ', '.join([str(int(v)) for v in sorted(x)])
    })
    g = g.sort_values('Sequence', key=lambda c: c.apply(lambda s: int(s.split(',')[0])))

    g = g.rename(columns={
        'Sequence': 'N° dos Pacotes',
        'A1': 'Address line 1',
        'A2': 'Address line 2',
        'Comp': 'Complemento',
        'Bairro': 'Neighborhood',
        'City': 'City',
        'Zipcode/Postal code': 'Zipcode/Postal code'
    })
    g = g[['N° dos Pacotes','Address line 1','Address line 2','Complemento','Neighborhood','City','Zipcode/Postal code']]

    saida = io.BytesIO()
    g.to_csv(saida, index=False)
    saida.seek(0)
    
    falta = 2 - uso_gratis.get(user_id, 0)
    if falta > 0:
        msg = f"Pronto! Corrigido pro Spok. ✅\nVocê ainda tem {falta} teste(s) grátis."
    else:
        msg = f"Pronto! Corrigido pro Spok. ✅\nVocê ainda tem {creditos.get(user_id, 0)} crédito(s)."
    
    await update.message.reply_document(document=saida, filename='corrigido_spok.csv', caption=msg)

app = Application.builder().token(TOKEN).build()
app.add_handler(MessageHandler(filters.Document.ALL, corrigir))
app.run_polling()
