"""Plano de compra e dicas do momento, gerados por REGRAS FIXAS a partir dos números do bot.

Nada aqui é texto livre: cada item sai de uma regra abaixo, com os valores do dia, e
carrega a própria regra no campo "regra" para quem quiser conferir de onde veio.
"""


def _brl(v, casas=2):
    return f"R$ {v:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _pct(v, casas=1):
    s = f"{abs(v):.{casas}f}".replace(".", ",")
    return ("+" if v > 0 else "−" if v < 0 else "") + s + "%"


def gerar(nome, simbolo, preco, nota, faixa_7d, barato_90d, spread_turismo, indice_noticias,
          n_noticias, fatores_noticias, derivado=False, atraso_min=0, teste=None):
    """Retorna {"plano": [...], "dicas": [...]}; cada item é {"texto", "regra"}.

    nome: "euro" | "dólar"; simbolo: "€" | "US$"; faixa_7d: (mín, máx) provável em 7 dias;
    barato_90d: limite dos 20% mais baratos dos últimos 90 dias; teste: {faixa: variação média
    em 15 dias} do teste no histórico; fatores_noticias: fatores mais citados nas manchetes.
    """
    lo, hi = faixa_7d
    alvo = max(lo, barato_90d) if barato_90d else lo
    teste = teste or {}
    plano = []

    # ---------------------------------------------------------------- plano, pela faixa da nota
    if nota >= 70:
        var = teste.get("COMPRAR AGORA")
        plano = [
            {"texto": f"Compre 2/3 agora, a {_brl(preco)}.",
             "regra": "nota ≥ 70" + (f" · no teste do último ano, o {nome} subiu em média "
                                    f"{_pct(var, 2)} nos 15 dias seguintes a esse sinal" if var is not None else "")},
            {"texto": "Deixe 1/3 para comprar nos próximos 7 dias.",
             "regra": "parcelar reduz o risco de errar o dia"},
        ]
    elif nota >= 55:
        plano = [
            {"texto": f"Compre metade agora, a {_brl(preco)}.", "regra": "nota entre 55 e 69"},
            {"texto": f"A outra metade: se o {nome} cair até {_brl(lo)}, ou em 7 dias pelo preço que estiver.",
             "regra": f"{_brl(lo)} = mínimo provável em 7 dias"},
        ]
    elif nota >= 42:
        plano = [
            {"texto": f"Divida a compra em 3 partes. 1ª parte hoje, a {_brl(preco)}.", "regra": "nota entre 42 e 54"},
            {"texto": f"2ª parte se o {nome} chegar a {_brl(lo)}.", "regra": f"{_brl(lo)} = mínimo provável em 7 dias"},
            {"texto": "3ª parte em 7 dias, pelo preço que estiver.", "regra": "prazo fixo evita esperar para sempre"},
        ]
    else:
        plano = [
            {"texto": "Agora, compre só o que for urgente.", "regra": "nota abaixo de 42"},
            {"texto": f"Para o resto, espere o {nome} chegar perto de {_brl(alvo)}.",
             "regra": f"maior valor entre o mínimo provável em 7 dias ({_brl(lo)}) e o limite dos "
                      f"20% mais baratos dos últimos 90 dias ({_brl(barato_90d)})"},
            {"texto": "Reavalie quando a nota passar de 55.", "regra": "nota ≥ 55 = bom momento"},
        ]

    # ---------------------------------------------------------------- dicas
    dicas = []
    if derivado:
        horas = f"{atraso_min / 60:.1f} h".replace(".", ",") if atraso_min >= 90 else f"{atraso_min:.0f} min"
        dicas.append({"texto": f"A cotação direta do {nome} está parada há {horas}. Confirme o preço na casa "
                               "de câmbio ou no banco antes de fechar.",
                      "regra": "cotação mais de 45 min atrás das outras moedas"})

    mil = 1000
    dicas.append({"texto": f"Em 7 dias, {simbolo} 1.000 devem custar entre {_brl(lo * mil, 0)} e {_brl(hi * mil, 0)}. "
                           f"Diferença de até {_brl((hi - lo) * mil, 0)} entre o melhor e o pior dia.",
                  "regra": "faixa provável pela volatilidade dos últimos 60 dias"})

    if spread_turismo:
        dicas.append({"texto": f"Em espécie (turismo), o {nome} custa {_pct(spread_turismo).lstrip('+')} a mais: "
                               f"{_brl(preco * mil * spread_turismo / 100, 0)} extras a cada {simbolo} 1.000.",
                      "regra": "venda turismo ÷ venda comercial, hoje"})

    if abs(indice_noticias) >= 0.3 and n_noticias:
        lado = "para cima" if indice_noticias > 0 else "para baixo"
        efeito = "pesa contra esperar" if indice_noticias > 0 else "favorece esperar"
        fatores = f" ({', '.join(fatores_noticias[:3])})" if fatores_noticias else ""
        dicas.append({"texto": f"As notícias dos últimos dias empurram o {nome} {lado}{fatores}. Isso {efeito}.",
                      "regra": f"índice das notícias {_pct(indice_noticias, 2).replace('%', '')} em "
                               f"{n_noticias} manchetes (de −1 a +1; a partir de ±0,30 vira dica)"})

    return {"plano": plano, "dicas": dicas}
