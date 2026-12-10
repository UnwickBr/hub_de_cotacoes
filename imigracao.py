"""Notícias de imigração em Espanha e Portugal (aba própria, separada das notícias de câmbio).

Cada manchete recebe o país (ES/PT) e os temas por regras fixas de palavras-chave.
Nada disso entra na nota de compra do euro ou do dólar.
"""
import re
import unicodedata
import time
from urllib.parse import quote

import pandas as pd

import db
import fontes


def _google(q, hl, gl, ceid, dias=7):
    return f"https://news.google.com/rss/search?q={quote(q)}+when:{dias}d&hl={hl}&gl={gl}&ceid={ceid}"


# nome: (url, país padrão). País None = o feed mistura os dois; vale o que o texto disser.
FEEDS = {
    "Google ES": (_google("inmigración OR inmigrantes OR regularización OR extranjería", "es", "ES", "ES:es"), "ES"),
    "Google PT": (_google('imigração OR imigrantes OR AIMA OR "autorização de residência"', "pt-PT", "PT", "PT:pt-150"), "PT"),
    "Google BR: Portugal": (_google("brasileiros Portugal imigração", "pt-BR", "BR", "BR:pt-419"), None),
    "Google BR: Espanha": (_google("brasileiros Espanha imigração", "pt-BR", "BR", "BR:pt-419"), None),
}

PAISES = {
    "PT": re.compile(r"portug|lisboa|porto\b|\baima\b|\bsef\b|(?-i:\bChega\b|\bCHEGA\b)|montenegro|seguran[çc]a social", re.I),
    "ES": re.compile(r"espa[nñ]|madri|barcelona|catalu|can[aá]ri|ceuta|melilla|\bvox\b|\bpp\b|s[aá]nchez|"
                     r"extranjer|arraigo|cayuco|patera", re.I),
}

# tema: regra. Uma manchete pode ter vários temas.
TEMAS = {
    "Leis e documentos": r"\bleis?\b|\bley(es)?\b|decreto|reforma|regulariza|nacionalidad|cidadania|ciudadan|"
                         r"vistos?\b|visados?\b|autoriza[çc][ãa]o de resid|residen[cç]ia|arraigo|\baima\b|"
                         r"extranjer[ií]a|reagrupa|manifesta[çc][ãa]o de interesse|\bnie\b|\btie\b",
    "Política": r"\bvox\b|\bpp\b|\bpsoe\b|(?-i:\bChega\b|\bCHEGA\b)|governo|gobierno|elei[çc]|elecci|parlament|congreso|"
                r"remigra|ministr|partido|direita|derecha",
    "Trabalho": r"trabalh|trabaj|emprego|empleo|cotiza|segur(an[çc]a|idad) social|sal[aá]ri|contrat|laboral|cotas?\b|cuotas?\b",
    "Integração e serviços": r"integra|escola|colegio|alumn|educa|ensino|sa[uú]de|sanidad|hospital|"
                             r"habita[çc]|vivienda|moradia|arrend|alquiler|idioma|l[ií]ngua",
    "Brasileiros": r"brasil",
    "Crimes e vítimas": r"crime|crimin|v[ií]tima|viol[eê]ncia|tr[aá]fico|explora|escrav|deten|pres[oa]s?\b|"
                        r"apav|racis|discrimin|ataque|agress",
    "Fronteiras e chegadas": r"fronteira|frontera|patera|cayuco|can[aá]ri|ceuta|melilla|resgat|rescat|"
                             r"chegad|llegad|deporta|expuls|irregular|ilegal|naufr",
}
TEMAS = {k: re.compile(v, re.I) for k, v in TEMAS.items()}
# manchete sobre outro país (e sem citar Portugal/Espanha) fica de fora
OUTROS = re.compile(r"\beua\b|estados unidos|ee\.? ?uu|\busa\b|trump|uscis|\bice\b|reino unido|londres|"
                    r"inglaterra|fran[çc]a|francia|alemanha|alemania|it[aá]lia|canad[aá]|irlanda|holanda|"
                    r"m[eé]xico|argentina|chile|jap[aã]o|austr[aá]lia|orlando|miami|texas|fl[oó]rida|nova (york|iorque)|"
                    r"calif[oó]rnia|luxemburgo|su[ií][çc]a|b[eé]lgica|su[eé]cia|gr[eé]cia|ucr[aâ]nia|angola|"
                    r"mo[çc]ambique|cabo verde|agente da imigra", re.I)
# precisa falar de imigração (os feeds dos jornais brasileiros trazem outros assuntos)
SOBRE_IMIGRACAO = re.compile(r"imigra|inmigra|migra|estrangeir|extranjer|autoriza[çc][ãa]o de resid|"
                             r"vistos?\b|visados?\b|nacionalidad|cidadania|\baima\b|arraigo|asilo|refugi|remigra", re.I)

ESQUEMA = """
CREATE TABLE IF NOT EXISTS noticias_imigracao (
    link       TEXT PRIMARY KEY,
    titulo     TEXT NOT NULL,
    fonte      TEXT,
    publicada  TEXT,                    -- horário de Brasília
    pais       TEXT,                    -- ES | PT | ES,PT
    temas      TEXT,                    -- separados por vírgula
    coletada   TEXT DEFAULT (datetime('now','localtime'))
);
"""


def classificar(titulo, resumo, pais_feed):
    """Retorna (país, temas) ou None se a manchete não for sobre imigração em ES/PT."""
    texto = f"{titulo} {resumo}"
    if not SOBRE_IMIGRACAO.search(texto):
        return None
    paises = [p for p, r in PAISES.items() if r.search(titulo)]
    if not paises:
        if OUTROS.search(titulo):
            return None
        paises = [pais_feed] if pais_feed else [p for p, r in PAISES.items() if r.search(texto)]
    if not paises:
        return None
    temas = [t for t, r in TEMAS.items() if r.search(texto)]
    return ",".join(sorted(paises)), ", ".join(temas)


# Bing Notícias: traz o endereço real da matéria, um resumo e, quase sempre, a imagem.
# (consulta, mercado, país padrão)
BING = [
    ("inmigración España", "es-ES", "ES"), ("inmigrantes España", "es-ES", "ES"),
    ("regularización inmigrantes", "es-ES", "ES"), ("extranjería España", "es-ES", "ES"),
    ("imigrantes Portugal", "pt-PT", "PT"), ("imigração Portugal", "pt-PT", "PT"),
    ("AIMA imigrantes", "pt-PT", "PT"), ("brasileiros Portugal", "pt-PT", "PT"),
    ("brasileiros Espanha imigração", "pt-BR", None),
]
NAVEGADOR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                           "(KHTML, like Gecko) Chrome/120 Safari/537.36"}
OG_IMAGEM = [re.compile(r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)(?::src)?["\'][^>]*content=["\']([^"\']+)', re.I),
             re.compile(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*(?:property|name)=["\'](?:og:image|twitter:image)', re.I)]


def _bing(q, mkt):
    import xml.etree.ElementTree as ET
    from urllib.parse import parse_qs, urlparse
    r = fontes.requests.get("https://www.bing.com/news/search", params={"q": q, "format": "rss", "mkt": mkt},
                            headers=NAVEGADOR, timeout=(10, 30))
    r.raise_for_status()
    itens = []
    for it in ET.fromstring(r.content).iter("item"):
        c = {x.tag.split("}")[-1]: (x.text or "").strip() for x in it}
        link = parse_qs(urlparse(c.get("link", "")).query).get("url", [c.get("link", "")])[0]
        pub = fontes._data(c.get("pubDate"))
        if not c.get("title") or not link or pub is None:
            continue
        itens.append({"titulo": fontes._limpar(c["title"]), "link": link, "fonte": c.get("Source") or "Bing",
                      "publicada": pub.strftime("%Y-%m-%d %H:%M:%S"), "resumo": fontes._limpar(c.get("description"))[:400],
                      "imagem": c.get("Image") or None})
    return itens


def _imagem_da_pagina(url):
    """Imagem de capa que o próprio jornal declara na página (og:image), como numa prévia de link."""
    try:
        with fontes.requests.get(url, headers=NAVEGADOR, timeout=(4, 6), stream=True) as r:
            if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
                return None
            html = r.raw.read(300_000, decode_content=True).decode("utf-8", "ignore")
    except Exception:
        return None
    for rx in OG_IMAGEM:
        m = rx.search(html)
        if m and m.group(1).startswith("http"):
            return fontes.html.unescape(m.group(1))
    return None


def _tentar(f, *args):
    try:
        return f(*args)
    except Exception:  # o Google e o Bing às vezes recusam uma vez; tenta de novo
        time.sleep(3)
        return f(*args)


def coletar(max_paginas=8):
    """Lê os feeds e grava as manchetes novas. Retorna (novas, erros)."""
    fontes_lidas = [(nome, lambda u=url: fontes._ler_feed(nome, u), pais) for nome, (url, pais) in FEEDS.items()]
    fontes_lidas += [(f"Bing: {q}", lambda q=q, m=m: _bing(q, m), pais) for q, m, pais in BING]
    linhas, erros, vistos = [], [], set()
    for nome, ler_fonte, pais in fontes_lidas:
        try:
            for n in _tentar(ler_fonte):
                if n["link"] in vistos:
                    continue
                vistos.add(n["link"])
                c = classificar(n["titulo"], n["resumo"], pais)
                if c:
                    linhas.append({"imagem": None, **n, "pais": c[0], "temas": c[1]})
        except Exception as e:  # uma fonte fora do ar não para as outras
            erros.append(f"{nome}: {e.__class__.__name__}")
    with db.conexao() as con:
        _preparar(con)
        conhecidos = {r[0] for r in con.execute("SELECT link FROM noticias_imigracao WHERE imagem IS NOT NULL")}
        # matérias do Bing sem imagem (têm o endereço real): busca a imagem na página do jornal
        faltam = [n for n in linhas if not n["imagem"] and "news.google.com" not in n["link"]
                  and n["link"] not in conhecidos][:max_paginas]
        for n in faltam:
            n["imagem"] = _imagem_da_pagina(n["link"])
        antes = con.total_changes
        con.executemany(
            """INSERT INTO noticias_imigracao (link, titulo, fonte, publicada, pais, temas, resumo, imagem)
               VALUES (:link, :titulo, :fonte, :publicada, :pais, :temas, :resumo, :imagem)
               ON CONFLICT(link) DO UPDATE SET imagem = COALESCE(noticias_imigracao.imagem, excluded.imagem),
                                               resumo = COALESCE(noticias_imigracao.resumo, excluded.resumo)""", linhas)
        return con.total_changes - antes, erros


def _preparar(con):
    con.executescript(ESQUEMA)
    cols = {c[1] for c in con.execute("PRAGMA table_info(noticias_imigracao)")}
    for col in ("resumo", "imagem"):
        if col not in cols:
            con.execute(f"ALTER TABLE noticias_imigracao ADD COLUMN {col} TEXT")


def reclassificar():
    """Aplica as regras atuais às manchetes guardadas; apaga as que deixaram de valer."""
    with db.conexao() as con:
        _preparar(con)
        for link, titulo, pais, resumo in con.execute(
                "SELECT link, titulo, pais, COALESCE(resumo, '') FROM noticias_imigracao").fetchall():
            c = classificar(titulo, resumo, pais if "," not in pais else None)
            if c:
                con.execute("UPDATE noticias_imigracao SET pais = ?, temas = ? WHERE link = ?", (*c, link))
            else:
                con.execute("DELETE FROM noticias_imigracao WHERE link = ?", (link,))


def ler(dias=30):
    with db.conexao() as con:
        _preparar(con)
        df = pd.read_sql_query(
            """SELECT titulo, fonte, link, publicada, pais, temas, resumo, imagem FROM noticias_imigracao
               WHERE publicada >= datetime('now', '-3 hours', ?) ORDER BY publicada DESC""",
            con, params=(f"-{dias} days",))
    # a mesma manchete vinda de duas fontes (Google e Bing): fica a que tem imagem, senão a mais antiga
    df["chave"] = df["titulo"].str.lower().str.replace(r"\W+", " ", regex=True).str.strip()
    df["_sem_img"] = df["imagem"].isna()
    df = df.sort_values(["_sem_img", "publicada"]).drop_duplicates("chave")
    return df.sort_values("publicada", ascending=False).drop(columns=["chave", "_sem_img"])


# ---------------------------------------------------------------- jornal: histórias e destaques

REDES = re.compile(r"facebook|instagram|youtube|tiktok|twitter|\bx\.com|linkedin|threads", re.I)
PESO_TEMA = {"Leis e documentos": 2.0, "Brasileiros": 1.5, "Trabalho": 1.0, "Política": 1.0,
             "Fronteiras e chegadas": 0.8, "Integração e serviços": 0.6, "Crimes e vítimas": 0.6}
PALAVRAS_VAZIAS = set("""para pela pelo pelos pelas como mais menos sobre entre desde quando onde porque
    este esta estes estas isso essa esse aquela aquele seus suas dele dela foram será serão está estão
    tiene tienen pero sobre entre desde cuando donde porque este esta estos estas como más menos según
    ante tras hasta para unos unas sido será están está""".split())


def _tokens(titulo):
    t = "".join(c for c in unicodedata.normalize("NFD", titulo.lower()) if unicodedata.category(c) != "Mn")
    return {w for w in re.findall(r"\w{4,}", t) if w not in PALAVRAS_VAZIAS}


def historias(df, agora=None):
    """Junta manchetes do mesmo fato (palavras em comum) e dá a cada história um peso para a capa.

    Peso = 2 por jornal que publicou + peso dos temas + até 4 pontos pela novidade (cai à metade a
    cada 24 h). Regras fixas: nada aqui é escrito ou escolhido por IA.
    """
    agora = agora or pd.Timestamp.now()
    grupos = []  # cada um: {"tok", "itens"}
    df = df.assign(titulo=df["titulo"]
                   .str.replace(r"^[^.]{2,40}\.\s*\.\s*", "", regex=True)   # "Observador. . Título"
                   .str.replace(r"(\s*#\w+)+\s*$", "", regex=True)          # hashtags no fim
                   .str.replace(r"\s*#(\w+)", r" \1", regex=True).str.strip())
    for r in df.sort_values("publicada").itertuples():
        tok = _tokens(r.titulo)
        alvo, melhor = None, 0.5
        for g in grupos:  # o grupo mais parecido, não o primeiro que servir
            inter = len(tok & g["tok"])
            sim = inter / min(len(tok), len(g["tok"])) if tok and g["tok"] else 0
            if inter >= 3 and sim >= melhor:
                alvo, melhor = g, sim
        if alvo:
            alvo["itens"].append(r)
            alvo["tok"] |= tok
        else:
            grupos.append({"tok": set(tok), "itens": [r]})

    def principal(it):
        """Manchete da história: de um jornal (não de rede social), de tamanho normal e a que mais
        divide palavras com as outras do grupo."""
        tks = [_tokens(x.titulo) for x in it]
        return it[max(range(len(it)), key=lambda i: (not REDES.search(it[i].fonte or ""), len(it[i].titulo) <= 160,
                                                     sum(len(tks[i] & o) for o in tks), -i))]

    # segunda passada: grupos cujas manchetes principais são quase iguais viram um só
    juntou = True
    while juntou:
        juntou = False
        for i in range(len(grupos)):
            ti = _tokens(principal(grupos[i]["itens"]).titulo)
            for j in range(i + 1, len(grupos)):
                tj = _tokens(principal(grupos[j]["itens"]).titulo)
                inter = len(ti & tj)
                if ti and tj and inter >= 4 and inter / min(len(ti), len(tj)) >= 0.6:
                    grupos[i]["itens"] += grupos.pop(j)["itens"]
                    juntou = True
                    break
            if juntou:
                break

    saida = []
    for g in grupos:
        it = g["itens"]
        princ = principal(it)
        fontes, vistas = [], set()
        for x in it:
            if x.fonte not in vistas:
                vistas.add(x.fonte)
                fontes.append({"fonte": x.fonte, "link": x.link, "titulo": x.titulo})
        temas = sorted({t.strip() for x in it for t in (x.temas or "").split(",") if t.strip()},
                       key=lambda t: -PESO_TEMA.get(t, 0))
        ultima = max(x.publicada for x in it)
        idade_h = max((agora - pd.Timestamp(ultima)).total_seconds() / 3600, 0)
        # imagem e resumo: os da manchete principal, senão os de outra matéria do mesmo fato
        imagem = next((x.imagem for x in [princ, *it] if isinstance(x.imagem, str) and x.imagem), None)
        if imagem and "bing.com/th" in imagem:
            imagem += "&w=960&h=540&c=7&rs=1"  # miniatura do Bing no tamanho de capa
        resumo = next((x.resumo for x in [princ, *it] if isinstance(x.resumo, str) and len(x.resumo) > 40), None)
        # link: prefere o endereço real do jornal ao redirecionamento do Google
        link = princ.link if "news.google.com" not in princ.link else \
            next((x.link for x in it if x.fonte == princ.fonte and "news.google.com" not in x.link), princ.link)
        peso = 2 * len(fontes) + sum(PESO_TEMA.get(t, 0) for t in temas) + 4 * 0.5 ** (idade_h / 24) + \
            (1.5 if imagem else 0)  # com foto, a história rende melhor na capa
        saida.append({"titulo": princ.titulo, "fonte": princ.fonte, "link": link,
                      "quando": ultima[:16], "primeira": princ.publicada[:16],
                      "paises": sorted({p for x in it for p in x.pais.split(",")}),
                      "temas": temas, "fontes": fontes, "peso": round(peso, 2),
                      "imagem": imagem, "resumo": resumo})
    return saida


if __name__ == "__main__":
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    novas, erros = coletar()
    print(f"{novas} manchetes novas", erros or "")
    for r in ler(7).head(15).itertuples():
        print(r.publicada[:16], r.pais, f"[{r.temas}]", r.titulo[:90])
