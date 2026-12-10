"""Transforma histórico e notícias numa nota de 0 a 100 de 'hora de comprar euro'.

A nota junta duas perguntas:
  1. O euro está BARATO agora?  (comparado com os últimos 90 dias)          peso 55%
  2. O euro tende a SUBIR em breve? (se sim, comprar logo é melhor)        peso 45%
     -> tendência de curto prazo, RSI (excesso de alta ou de queda) e notícias.

Nenhum indicador prevê câmbio com segurança. A nota ajuda a não comprar no pior
momento e a parcelar a compra; não é garantia.
"""
import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd


def serie_diaria(df_cotacoes):
    """Um preço por dia (último do dia), usando o preço de venda (o que você paga)."""
    if df_cotacoes.empty:
        return pd.Series(dtype=float)
    s = df_cotacoes.set_index("data_hora")["venda"].sort_index()
    return s.resample("D").last().dropna()


def rsi(serie, janela=14):
    delta = serie.diff()
    ganho = delta.clip(lower=0).ewm(alpha=1 / janela, adjust=False).mean()
    perda = (-delta.clip(upper=0)).ewm(alpha=1 / janela, adjust=False).mean()
    rs = ganho / perda.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(50)


@dataclass
class Analise:
    preco: float
    nota: float
    recomendacao: str
    emoji: str
    percentil_90d: float
    media_30d: float
    minima_90d: float
    maxima_90d: float
    rsi: float
    tendencia: float          # % de variação em 7 dias (médias de 3 dias)
    noticias: float           # -1 .. +1
    n_noticias: int
    faixa_7d: tuple           # (mínimo provável, máximo provável) em 7 dias
    motivos: list = field(default_factory=list)
    componentes: dict = field(default_factory=dict)   # peças da nota, para o painel


def _componentes(s, termo_noticias=0.0):
    """Calcula os componentes da nota para o último ponto da série s."""
    preco = s.iloc[-1]
    janela = s.iloc[-90:]
    percentil = (janela < preco).mean()                # 0 = mais barato dos 90 dias
    media30 = s.iloc[-30:].mean()
    desvio30 = s.iloc[-30:].std() or 1e-9
    z = (preco - media30) / desvio30

    valor = 0.7 * (1 - percentil) + 0.3 * (1 - (math.tanh(z / 2) + 1) / 2)

    # média dos últimos 3 dias contra a mesma média 7 dias antes: reage rápido sem
    # ser enganada por um único dia (a média de 7 dias atrasava e invertia o sinal)
    m3 = s.rolling(3).mean()
    tendencia = (m3.iloc[-1] / m3.iloc[-8] - 1) * 100 if len(s) >= 15 else 0.0
    r = rsi(s).iloc[-1]

    # direção esperada do euro (-1 cai ... +1 sobe)
    d_tend = math.tanh(tendencia / 1.5)                # momento de curto prazo
    d_rsi = -((r - 50) / 50)                           # reversão: RSI alto tende a corrigir
    direcao = 0.35 * d_tend + 0.25 * d_rsi + 0.40 * termo_noticias
    if termo_noticias == 0.0:                          # sem notícias, redistribui o peso
        direcao = 0.58 * d_tend + 0.42 * d_rsi

    nota = 100 * (0.55 * valor + 0.45 * (direcao + 1) / 2)
    return dict(preco=preco, percentil=percentil, media30=media30, z=z, valor=valor,
                tendencia=tendencia, rsi=r, direcao=direcao, nota=nota, janela=janela,
                d_tend=d_tend, d_rsi=d_rsi)


def classificar_nota(nota):
    if nota >= 70:
        return "COMPRAR AGORA", "🟢"
    if nota >= 55:
        return "BOM MOMENTO: compre uma parte", "🟢"
    if nota >= 42:
        return "NEUTRO: parcele ou compre só o necessário", "🟡"
    return "ESPERAR", "🔴"


def analisar(df_cotacoes, termo_noticias=0.0, n_noticias=0, preco_atual=None, moeda="euro"):
    s = serie_diaria(df_cotacoes)
    if len(s) < 30:
        raise ValueError("Histórico insuficiente: rode `python bot.py coletar` primeiro.")
    if preco_atual:
        s.iloc[-1] = preco_atual
    c = _componentes(s, termo_noticias)

    retornos = np.log(s).diff().dropna().iloc[-60:]
    vol7 = retornos.std() * math.sqrt(7)
    faixa = (c["preco"] * math.exp(-vol7), c["preco"] * math.exp(vol7))

    motivos = []
    p = c["percentil"] * 100
    if p <= 20:
        motivos.append(f"Preço entre os {max(p, 1):.0f}% mais baixos dos últimos 90 dias.")
    elif p >= 80:
        motivos.append(f"Preço caro: acima de {p:.0f}% dos dias dos últimos 90 dias.")
    else:
        motivos.append(f"Preço no meio da faixa de 90 dias (percentil {p:.0f}).")
    if c["tendencia"] > 0.4:
        motivos.append(f"Tendência de alta na última semana (+{c['tendencia']:.1f}%): esperar pode sair mais caro.")
    elif c["tendencia"] < -0.4:
        motivos.append(f"Tendência de queda na última semana ({c['tendencia']:.1f}%): pode valer esperar alguns dias.")
    else:
        motivos.append("Sem tendência clara na última semana.")
    if c["rsi"] >= 70:
        motivos.append(f"RSI {c['rsi']:.0f}: subiu rápido demais, costuma corrigir para baixo.")
    elif c["rsi"] <= 30:
        motivos.append(f"RSI {c['rsi']:.0f}: caiu rápido demais, costuma repicar para cima.")
    if n_noticias:
        if termo_noticias > 0.15:
            motivos.append(f"Notícias recentes pressionam o {moeda} para CIMA (índice {termo_noticias:+.2f}).")
        elif termo_noticias < -0.15:
            motivos.append(f"Notícias recentes pressionam o {moeda} para BAIXO (índice {termo_noticias:+.2f}).")
        else:
            motivos.append(f"Notícias sem direção clara (índice {termo_noticias:+.2f}).")

    rec, emoji = classificar_nota(c["nota"])
    return Analise(
        preco=c["preco"], nota=c["nota"], recomendacao=rec, emoji=emoji,
        percentil_90d=c["percentil"], media_30d=c["media30"],
        minima_90d=c["janela"].min(), maxima_90d=c["janela"].max(),
        rsi=c["rsi"], tendencia=c["tendencia"], noticias=termo_noticias,
        n_noticias=n_noticias, faixa_7d=faixa, motivos=motivos,
        componentes={
            # cada peça em -1..+1, onde +1 = favorece comprar AGORA
            "Preço barato (90d)": round(c["valor"] * 2 - 1, 3),
            "Tendência da semana": round(c["d_tend"], 3),
            "RSI (reversão)": round(c["d_rsi"], 3),
            "Notícias": round(termo_noticias, 3),
        },
    )


def validar(df_cotacoes, horizonte=15):
    """Teste no passado (só a parte técnica; não há notícias antigas guardadas).

    Para cada dia, calcula a nota e compara com quanto o euro andou nos `horizonte`
    dias seguintes. Se a nota funciona, notas altas deveriam vir antes de ALTAS
    (comprar cedo foi bom) e notas baixas antes de QUEDAS (esperar foi bom).
    """
    s = serie_diaria(df_cotacoes)
    linhas = []
    for i in range(90, len(s) - horizonte):
        c = _componentes(s.iloc[: i + 1])
        futuro = s.iloc[i + 1 : i + 1 + horizonte]
        linhas.append({
            "data": s.index[i],
            "nota": c["nota"],
            "var_futura_%": (futuro.iloc[-1] / s.iloc[i] - 1) * 100,
            "economia_vs_media_%": (futuro.mean() / s.iloc[i] - 1) * 100,
        })
    df = pd.DataFrame(linhas)
    if df.empty:
        return df, None
    df["faixa"] = df["nota"].apply(lambda n: classificar_nota(n)[0].split(":")[0])
    resumo = df.groupby("faixa").agg(
        dias=("nota", "size"),
        var_media_15d=("var_futura_%", "mean"),
        comprar_foi_melhor=("economia_vs_media_%", lambda x: (x > 0).mean() * 100),
    ).round(2)
    return df, resumo
