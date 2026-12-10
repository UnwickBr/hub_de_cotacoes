"""Classifica manchetes pelo efeito provável no euro e no dólar, medidos em reais.

Cada notícia recebe duas pontuações:
    pontuacao      -> efeito no EUR/BRL  (> 0 = euro deve SUBIR, < 0 = euro deve CAIR)
    pontuacao_usd  -> efeito no USD/BRL  (> 0 = dólar deve SUBIR, < 0 = dólar deve CAIR)

Fatores do Brasil (Selic, fiscal, fluxo) mexem nas duas moedas. BCE e economia
europeia mexem só no euro. Fed e aversão global a risco pesam mais no dólar.

É um léxico de regras, não um modelo de linguagem: rápido, transparente e fácil de
ajustar. Edite REGRAS para refinar.
"""
import math
import re
import unicodedata
from datetime import datetime

from fontes import BRASILIA


def normalizar(texto):
    texto = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in texto if not unicodedata.combining(c))


# (padrão regex sobre texto normalizado sem acentos, peso no EURO, peso no DÓLAR, explicação)
REGRAS = [
    # --- movimento direto das moedas
    (r"\beuro (sobe|dispara|avanca|renova|bate recorde|fecha em alta|tem alta)", +2, 0, "euro em alta"),
    (r"\beuro (cai|recua|despenca|fecha em queda|tem queda|perde)", -2, 0, "euro em queda"),
    (r"\bdolar (sobe|dispara|avanca|salta|renova|bate|fecha em alta|tem alta)", +1.5, +2.5, "dólar em alta"),
    (r"\bdolar (cai|recua|despenca|fecha em queda|tem queda|perde)", -1.5, -2.5, "dólar em queda"),
    (r"\breal (se desvaloriza|perde|enfraquece|cai)", +2, +2, "real se desvaloriza"),
    (r"\breal (se valoriza|ganha|fortalece|sobe)", -2, -2, "real se valoriza"),
    (r"\bmoedas emergentes (caem|recuam|perdem)", +1, +1, "emergentes em queda"),
    (r"\bmoedas emergentes (sobem|avancam|ganham)", -1, -1, "emergentes em alta"),
    (r"(dxy|indice do dolar|dollar index).{0,30}(sobe|avanca|alta|rises|gains)", -0.5, +1.5, "dólar forte no mundo"),
    (r"(dxy|indice do dolar|dollar index).{0,30}(cai|recua|queda|falls|drops)", +0.5, -1.5, "dólar fraco no mundo"),

    # --- juros no Brasil (juro alto atrai capital e fortalece o real)
    # Só verbos de decisão: evita confundir com "PIB em queda" ou "alta de juros nos EUA"
    (r"\b(copom|bc|banco central)\b.{0,25}\b(eleva|sobe|aumenta|elevar|subir|aumentar)\b.{0,15}(selic|juros|taxa)", -1.5, -1.5, "Selic em alta"),
    (r"\b(alta|aumento|elevacao) (da|na) selic|\bselic sobe", -1.5, -1.5, "Selic em alta"),
    (r"\b(copom|bc|banco central)\b.{0,25}\b(corta|reduz|cortar|reduzir)\b.{0,15}(selic|juros|taxa)", +1.5, +1.5, "Selic em queda"),
    (r"\b(corte|cortes|queda|reducao) (da|na|de) (selic|juros basicos)|\bselic cai", +1.5, +1.5, "Selic em queda"),

    # --- juros na zona do euro (BCE): mexem no euro, quase nada no dólar
    # só verbos de decisão sobre juros; "Ibovespa sobe à espera do Fed" não conta
    (r"\b(bce|ecb|lagarde)\b.{0,50}\b(eleva|elevar|elevou|aumenta|aumentar|alta de juros|hike|hikes|raise|raises|hawkish)\b", +1.5, 0, "BCE mais duro"),
    (r"\b(bce|ecb|lagarde)\b.{0,50}\b(corta|cortar|reduz|reduzir|corte de juros|cut|cuts|lowers|dovish|afrouxa)\b", -1.5, 0, "BCE afrouxando"),

    # --- juros nos EUA (Fed): pesam mais no dólar
    (r"\b(fed|federal reserve|powell)\b.{0,40}\b(eleva|elevar|elevou|aumenta|aumentar|alta de juros|hike|hikes|raise|raises|hawkish)\b", +1, +2, "Fed mais duro"),
    (r"\b(fed|federal reserve|powell)\b.{0,40}\b(corta|cortar|reduz|reduzir|corte de juros|cut|cuts|dovish)\b", -1, -2, "Fed afrouxando"),
    (r"(treasur|juros americanos|rendimento dos titulos americanos).{0,30}(sobe|sobem|dispara|avanca|alta)", 0, +1, "juros americanos em alta"),

    # --- risco fiscal e político no Brasil (as duas moedas)
    (r"(risco|piora|deterioracao|rombo|deficit|furo|descontrole|preocupacao).{0,20}fiscal", +2, +2, "risco fiscal"),
    (r"fiscal.{0,30}(piora|preocupa|risco|rombo|deficit)", +2, +2, "risco fiscal"),
    (r"(gastos|despesas) (publicos|do governo).{0,20}(sobem|crescem|aumentam|disparam)", +1.5, +1.5, "gastos em alta"),
    (r"(superavit|melhora fiscal|resultado primario positivo|cumpre (a )?meta fiscal|corte de gastos)", -1.5, -1.5, "melhora fiscal"),
    (r"(divida publica).{0,20}(sobe|cresce|recorde|dispara)", +1.5, +1.5, "dívida em alta"),
    (r"(rebaixa|rebaixamento|downgrade).{0,40}(brasil|nota|rating)", +2.5, +2.5, "rebaixamento de nota"),
    (r"(eleva|melhora|upgrade|grau de investimento).{0,40}(nota|rating|brasil)", -2, -2, "melhora de nota"),
    # crise política na Europa enfraquece o euro; precisa vir antes da regra do Brasil
    (r"(franca|frances|alemanha|alemao|italia|europa|europeu|zona do euro).{0,60}(crise politica|instabilidade|tensao politica|queda do governo|governo cai)"
     r"|(crise politica|instabilidade|tensao politica).{0,30}(franca|alemanha|italia|europa)", -1.5, 0, "crise política na Europa"),
    (r"(crise politica|instabilidade|impeachment|incerteza eleitoral|tensao politica)", +1.5, +1.5, "instabilidade política"),
    (r"(fuga de capital|saida de (dolares|recursos|capital)|fluxo cambial negativo)", +1.5, +1.5, "saída de capital"),
    (r"(entrada de (dolares|recursos|capital)|fluxo cambial positivo|investimento estrangeiro (cresce|recorde|sobe))", -1.5, -1.5, "entrada de capital"),
    (r"\biof\b.{0,30}(sobe|aumenta|eleva|alta)", +1, +1, "IOF mais caro"),

    # --- cenário externo
    (r"(aversao ao risco|risk[- ]off|panico|turbulencia|sell[- ]?off)", +1.5, +2, "aversão a risco"),
    (r"(apetite (por|a|ao) risco|risk[- ]on)", -1, -1.5, "apetite a risco"),
    (r"(petroleo|minerio|commodities|soja).{0,20}(sobe|sobem|dispara|alta|avanca)", -1, -1, "commodities em alta"),
    (r"(petroleo|minerio|commodities|soja).{0,20}(cai|caem|despenca|queda|recua)", +1, +1, "commodities em queda"),
    (r"(guerra|conflito|tarifa|tarifaco).{0,40}(brasil|emergentes)", +1.5, +1.5, "tensão comercial ou geopolítica"),

    # --- economia europeia: só o euro
    (r"(zona do euro|eurozone|europa|alemanha|germany).{0,40}(recessao|contracao|encolhe|desacelera|recession|contracts)", -1.5, 0, "economia europeia fraca"),
    (r"(zona do euro|eurozone|alemanha|germany).{0,40}(cresce|acelera|expande|surpreende|grows|beats)", +1, 0, "economia europeia forte"),
    (r"(inflacao|inflation).{0,30}(zona do euro|eurozone).{0,30}(sobe|acelera|rises|higher)", +1, 0, "inflação europeia em alta"),

    # --- economia americana: só o dólar
    (r"(payroll|economia americana|economia dos eua|pib dos eua|us economy).{0,40}(forte|cresce|surpreende|acelera|beats|strong)", 0, +1, "economia americana forte"),
    (r"(payroll|economia americana|economia dos eua|pib dos eua|us economy).{0,40}(fraca|desacelera|recessao|encolhe|misses|weak)", 0, -1, "economia americana fraca"),
    (r"(inflacao|cpi|inflation).{0,30}(eua|americana|us\b).{0,30}(sobe|acelera|rises|higher|hot)", 0, +1, "inflação americana em alta"),
]
REGRAS = [(re.compile(p), we, wu, e) for p, we, wu, e in REGRAS]

# Palavras que tornam a notícia relevante para o câmbio, mesmo sem regra acionada
RELEVANTES = re.compile(
    r"\b(euro|cambio|dolar|real|selic|copom|bce|ecb|lagarde|fiscal|juros|"
    r"inflacao|ipca|banco central|fed|haddad|galipolo|forex|eur/brl|usd/brl)\b"
)


def classificar(titulo, resumo=""):
    """Retorna (pontos no euro, pontos no dólar, termos) ou None se não é relevante."""
    texto = normalizar(f"{titulo}. {resumo}")
    if not RELEVANTES.search(texto):
        return None
    p_eur, p_usd, termos = 0.0, 0.0, []
    vistos = set()
    if PEDIDO.search(texto):  # alguém pedindo corte/alta não é decisão do BC
        vistos.update({"Selic em alta", "Selic em queda"})
    for padrao, w_eur, w_usd, explicacao in REGRAS:
        if explicacao in vistos:
            continue
        if padrao.search(texto):
            p_eur += w_eur
            p_usd += w_usd
            if explicacao:
                termos.append(explicacao)
                vistos.add(explicacao)
                vistos.update(SUPRIME.get(explicacao, ()))
    return p_eur, p_usd, termos


PEDIDO = re.compile(r"(cobra|pede|pedem|defende|reivindica|pressiona)\w* .{0,15}(reducao|corte|queda|alta|aumento)")

# uma regra mais específica desliga outra mais genérica
SUPRIME = {"crise política na Europa": {"instabilidade política"}}


def preparar(noticias):
    """Classifica e filtra; devolve só as relevantes, prontas para o banco."""
    saida = []
    for n in noticias:
        r = classificar(n["titulo"], n.get("resumo", ""))
        if r is None:
            continue
        p_eur, p_usd, termos = r
        saida.append({**n, "pontuacao": p_eur, "pontuacao_usd": p_usd, "termos": ", ".join(termos)})
    return saida


COLUNA = {"EUR": "pontuacao", "USD": "pontuacao_usd"}


def termometro(df_noticias, moeda="EUR", meia_vida_h=24):
    """Agrega as notícias recentes num índice de -1 (moeda deve cair) a +1 (deve subir).

    Notícias mais novas pesam mais (decaimento exponencial com meia-vida de 24h).
    A mesma história repetida por vários sites perde peso: a k-ésima notícia com os
    mesmos fatores no mesmo dia vale 1/k².
    """
    col = COLUNA[moeda]
    if df_noticias.empty:
        return 0.0, 0
    agora = datetime.now(BRASILIA).replace(tzinfo=None)
    soma, n, repeticoes = 0.0, 0, {}
    for _, linha in df_noticias.sort_values("publicada", ascending=False).iterrows():
        if not linha[col]:
            continue
        chave = (linha["termos"], linha["publicada"].date())
        repeticoes[chave] = repeticoes.get(chave, 0) + 1
        idade_h = max((agora - linha["publicada"]).total_seconds() / 3600, 0)
        soma += linha[col] * 0.5 ** (idade_h / meia_vida_h) / repeticoes[chave] ** 2
        n += 1
    return math.tanh(soma / 4), n
