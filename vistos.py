"""Facilidade de imigrar: nota de 0 a 100 para cada visto, por REGRAS FIXAS.

Os fatos (requisitos, valores, fontes) ficam em vistos.json, com a data em que foram conferidos.
Aqui só se aplicam regras de pontuação iguais para todos os vistos. Cada ponto ganho ou perdido
vira uma linha da explicação. Nada é escrito ou avaliado por IA.

Perfil: brasileiro sem outra cidadania europeia.
"""
import json
import re
from pathlib import Path

import pandas as pd

ARQUIVO = Path(__file__).with_name("vistos.json")

# faixas da renda exigida, em múltiplos do salário mínimo do país: (até, pontos)
FAIXAS_RENDA = [(1.0, -8), (1.5, -15), (2.5, -22), (3.5, -28), (float("inf"), -34)]

REGRAS = {  # critério: (pontos, explicação)
    "oferta_emprego": (-30, "exige oferta de emprego antes de ir, difícil de conseguir à distância"),
    "contrato_local": (-10, "exige contrato de trabalho de pelo menos 20 h por semana, assinado já no país"),
    "situacao_nacional_emprego": (-12, "a vaga precisa estar na lista de profissões em falta ou a empresa provar que não achou candidato local"),
    "qualificacao": (-10, "exige diploma superior ou 3 anos de experiência"),
    "vinculo_remoto": (-10, "exige trabalho remoto para empresa estrangeira já existente"),
    "renda_passiva": (-15, "a renda precisa ser passiva (aposentadoria, aluguéis, investimentos), não salário"),
    "reserva_propria": (-10, "precisa se manter com poupança ou renda própria"),
    "matricula": (-8, "exige aceite numa instituição de ensino"),
    "custo_estudos": (-10, "tem custo de matrícula e mensalidades"),
    "risco_politico": (-15, "o novo governo propõe restringir ou acabar com esta via"),
    "prazo_apertado": (-8, "prazo curto para pedir: fora dele, o pedido é recusado"),
    "pedido_no_pais": (+5, "o pedido é feito já no país, sem visto no consulado antes"),
}
TRABALHO = {"livre": (0, None), "limitado": (-5, "trabalho limitado a 30 h por semana"),
            "nao": (-12, "não permite trabalhar")}
FAIXAS_NOTA = [(70, "Fácil"), (50, "Moderado"), (30, "Difícil"), (0, "Muito difícil")]


def carregar():
    return json.loads(ARQUIVO.read_text(encoding="utf-8"))


def _brl(v):
    return f"€{v:,.0f}".replace(",", ".")


def pontuar(visto, pais):
    """Retorna (nota, faixa, linhas). Cada linha: {"pontos", "texto"}. Nota None se não houver nota."""
    if visto.get("disponivel") is not True:
        return None, "Indisponível" if visto.get("disponivel") is False else "Sem nota", []
    c = visto.get("criterios", {})
    linhas = []

    renda = c.get("renda_mensal_eur")
    if renda:
        mult = renda / pais["salario_minimo"]
        pts = next(p for lim, p in FAIXAS_RENDA if mult <= lim)
        linhas.append({"pontos": pts, "texto": f"renda exigida de {_brl(renda)}/mês = {f'{mult:.1f}'.replace('.', ',')}× o salário mínimo local"})

    for chave, (pts, texto) in REGRAS.items():
        if c.get(chave):
            linhas.append({"pontos": pts, "texto": texto})

    pts, texto = TRABALHO.get(c.get("trabalho", "livre"), (0, None))
    if texto:
        linhas.append({"pontos": pts, "texto": texto})

    anos = c.get("pre_requisito_anos")
    if anos:
        linhas.append({"pontos": -35, "texto": f"exige já morar {anos} anos no país antes de pedir, muitas vezes sem documentos"})

    if pais.get("fila_aima"):
        linhas.append({"pontos": -8, "texto": "fila da AIMA: a autorização de residência costuma levar vários meses"})
    if pais.get("mesmo_idioma"):
        linhas.append({"pontos": +5, "texto": "mesmo idioma: sem barreira de língua"})

    if c.get("conta_cidadania"):
        a = pais["anos_cidadania"]
        pts = 8 if a <= 2 else 4 if a <= 5 else 0
        if pts:
            linhas.append({"pontos": pts, "texto": f"nacionalidade possível após {a} anos de residência legal"})
    else:
        linhas.append({"pontos": -6, "texto": "o tempo neste visto não conta para a nacionalidade"})

    nota = max(0, min(100, 100 + sum(l["pontos"] for l in linhas)))
    faixa = next(nome for lim, nome in FAIXAS_NOTA if nota >= lim)
    return nota, faixa, linhas


def alertas(visto, pais, noticias, dias=21):
    """Notícias recentes que citam este visto: avisam que a regra pode ter mudado."""
    if noticias is None or noticias.empty:
        return []
    rx = re.compile(visto.get("palavras_noticias") or r"(?!)", re.I)
    corte = (pd.Timestamp.now() - pd.Timedelta(days=dias)).strftime("%Y-%m-%d")
    df = noticias[noticias["pais"].str.contains(visto["pais"]) & (noticias["publicada"] >= corte)]
    df = df[df["titulo"].str.contains(rx) & df["temas"].str.contains("Leis e documentos|Política", regex=True)]
    from imigracao import _tokens
    saida, vistos = [], []
    for r in df.itertuples():  # a mesma notícia em vários jornais aparece uma vez só
        tk = _tokens(r.titulo)
        if any(len(tk & o) / max(1, min(len(tk), len(o))) >= 0.5 for o in vistos):
            continue
        vistos.append(tk)
        saida.append({"titulo": r.titulo, "fonte": r.fonte, "link": r.link, "quando": r.publicada[:10]})
        if len(saida) == 3:
            break
    return saida


def painel(noticias=None):
    dados = carregar()
    saida = []
    for v in dados["vistos"]:
        pais = dados["paises"][v["pais"]]
        nota, faixa, linhas = pontuar(v, pais)
        saida.append({**v, "nota": nota, "faixa": faixa, "explicacao": linhas,
                      "alertas": alertas(v, pais, noticias)})
    saida.sort(key=lambda v: (v["nota"] is None, -(v["nota"] or 0)))
    return {"perfil": dados["perfil"], "conferido_em": dados["conferido_em"], "aviso": dados["aviso"],
            "documentos": dados.get("documentos", []),
            "paises": dados["paises"], "vistos": saida,
            "regras": tabela_regras()}


def tabela_regras():
    """Todas as regras, para a página mostrar como a nota é calculada."""
    linhas = []
    ant = 0
    for lim, pts in FAIXAS_RENDA:
        faixa = f"acima de {ant:g}×" if lim == float("inf") else f"até {lim:g}×" if not ant else f"de {ant:g}× a {lim:g}×"
        linhas.append({"pontos": pts, "texto": f"renda exigida {faixa} o salário mínimo local".replace(".", ",")})
        ant = lim
    linhas += [{"pontos": p, "texto": t} for p, t in REGRAS.values()]
    linhas += [{"pontos": p, "texto": t} for p, t in TRABALHO.values() if t]
    linhas += [{"pontos": -35, "texto": "exige já morar no país antes de pedir"},
               {"pontos": -8, "texto": "Portugal: fila da AIMA para a autorização de residência"},
               {"pontos": +5, "texto": "mesmo idioma (Portugal)"},
               {"pontos": +8, "texto": "nacionalidade em até 2 anos (+4 em até 5 anos; 0 acima)"},
               {"pontos": -6, "texto": "o tempo no visto não conta para a nacionalidade"}]
    return {"base": 100, "linhas": linhas,
            "faixas": [{"min": lim, "nome": nome} for lim, nome in FAIXAS_NOTA]}


if __name__ == "__main__":
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    for v in painel()["vistos"]:
        print(f"{v['pais']} {v['nome']:<32} {v['nota'] if v['nota'] is not None else '—':>4}  {v['faixa']}")
        for l in v["explicacao"]:
            print(f"      {l['pontos']:+4d}  {l['texto']}")
