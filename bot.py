"""Bot de câmbio: acompanha euro, dólar e real, guarda histórico, lê notícias e diz se é
hora de comprar euro ou dólar.

Uso:
    python bot.py coletar     # baixa cotações, histórico e notícias (rode primeiro)
    python bot.py status      # mostra cotações e a recomendação de cada moeda
    python bot.py monitorar   # roda sem parar, coleta a cada N minutos e avisa mudanças
    python bot.py validar     # testa a nota no histórico do último ano
    python bot.py painel      # abre o painel web (http://localhost:8050)
"""
import subprocess
import sys
import time
from datetime import datetime

import requests

import analise
import db
import fontes
import noticias
from config import (INTERVALO_MIN, MOEDAS, NOTIFICAR_WINDOWS, PAR_CRUZADO, PARES,
                    PRECO_ALVO, TELEGRAM_CHAT_ID, TELEGRAM_TOKEN)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ATRASO_MAX_MIN = 45  # cotação direta mais velha que isso (vs. as outras) é considerada parada
LIMITE_NOTICIA_FORTE = 3.5        # pontos para uma manchete virar alerta (uma só "dólar sobe" vale 2,5)
INTERVALO_AVISO_NOTICIAS_MIN = 60  # no máximo um aviso de notícias por hora


def brl(v, casas=4):
    return f"R$ {v:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


# ------------------------------------------------------------------ coleta

def coletar(silencioso=False):
    log = (lambda *a: None) if silencioso else print
    atuais = fontes.cotacao_atual()
    novas = db.salvar_cotacoes(list(atuais.values()))
    if len(atuais) < len(PARES):  # fonte reserva sem algum par (ex.: turismo): usa o último guardado
        try:
            atuais = {**ultimas_cotacoes(), **atuais}
        except Exception:
            pass

    erros_hist = []
    for par in PARES:
        if len(db.ler_cotacoes(par)) < 200:
            log(f"Baixando histórico de {PARES[par]}...")
            try:
                novas += db.salvar_cotacoes(fontes.historico(par))
            except Exception as e:  # um par sem histórico não impede os outros
                erros_hist.append(f"{par}: {e.__class__.__name__}")
    if erros_hist:
        log("Histórico com erro: " + "; ".join(erros_hist))

    brutas, erros = fontes.noticias()
    relevantes = noticias.preparar(brutas)
    ja_vistas = db.links_conhecidos(n["link"] for n in relevantes)
    n_novas = db.salvar_noticias(relevantes)
    db.reclassificar(noticias.classificar)
    log(f"Cotações novas: {novas} | notícias lidas: {len(brutas)}, relevantes: "
        f"{len(relevantes)}, novas: {n_novas}")
    if erros:
        log("Feeds com erro: " + "; ".join(erros))
    # só notícias que nunca estiveram no banco: reiniciar o bot não repete avisos
    fortes = [n for n in relevantes if n["link"] not in ja_vistas
              and max(abs(n["pontuacao"]), abs(n["pontuacao_usd"])) >= LIMITE_NOTICIA_FORTE]
    return atuais, fortes


def euro_derivado(atuais):
    """Euro em reais calculado pelas outras duas moedas: dólar em reais × euro em dólares.

    Retorna (valor derivado, minutos de atraso da cotação direta do euro) ou None.
    Serve para conferir a cotação direta, que às vezes fica parada na API.
    """
    usd, cruz, eur = atuais.get("USD-BRL"), atuais.get(PAR_CRUZADO), atuais.get("EUR-BRL")
    if not (usd and cruz and eur):
        return None
    derivado = usd["venda"] * cruz["venda"]
    atraso = (min(usd["ts"], cruz["ts"]) - eur["ts"]) / 60
    return derivado, max(atraso, 0)


def preco_vigente(moeda, atuais=None):
    """Preço comercial a usar agora: o direto, ou uma reserva se o direto estiver parado.

    Retorna (preço, fonte, minutos de atraso do direto). fonte: False (direto), "calculado"
    (dólar × euro/dólar, só para o euro) ou "yahoo" (Yahoo Finance, fonte independente).
    """
    atuais = atuais or ultimas_cotacoes()
    par = MOEDAS[moeda]["par"]
    d = atuais[par]
    reservas = []  # (ts, preço, fonte)
    if moeda == "EUR":
        usd, cruz = atuais.get("USD-BRL"), atuais.get(PAR_CRUZADO)
        if usd and cruz:
            reservas.append((min(usd["ts"], cruz["ts"]), usd["venda"] * cruz["venda"], "calculado"))
    try:
        y = db.ultimo_intraday(par + fontes.SUFIXO_YAHOO)
    except Exception:
        y = None
    if y:  # o Yahoo dá o preço do meio; somar meio spread o põe na mesma base da venda
        reservas.append((y[0], y[1] + (d["venda"] - d["compra"]) / 2, "yahoo"))
    if not reservas:
        return d["venda"], False, 0
    mais_novo = max(r[0] for r in reservas)
    atraso = (mais_novo - d["ts"]) / 60
    if atraso <= ATRASO_MAX_MIN:
        return d["venda"], False, 0
    # a primeira reserva que estiver em dia (o calculado vem antes: mesma fonte e mesma base de preço)
    ts, preco, fonte = next(r for r in reservas if (mais_novo - r[0]) / 60 <= ATRASO_MAX_MIN)
    return preco, fonte, atraso


def analisar_agora(moeda, atuais=None):
    m = MOEDAS[moeda]
    termo, n = noticias.termometro(db.ler_noticias(dias=4), moeda)
    preco, _, _ = preco_vigente(moeda, atuais)
    return analise.analisar(db.ler_cotacoes(m["par"]), termo, n, preco_atual=preco,
                            moeda=m["nome"].lower())


# ------------------------------------------------------------------ saída

def texto_moeda(moeda, a, atuais):
    m = MOEDAS[moeda]
    com, tur = atuais.get(m["par"]), atuais.get(m["turismo"])
    linhas = [f"{a.emoji} {m['nome'].upper()}: {a.recomendacao}  (nota {a.nota:.0f}/100)"]
    if com:
        linhas.append(f"   Comercial {brl(com['venda'])} ({com['variacao']:+.2f}% hoje) · {com['data_hora'][11:16]}")
        preco, derivado, atraso = preco_vigente(moeda, atuais)
        if derivado:
            origem = "Pelo dólar × euro/dólar" if derivado == "calculado" else "Pelo Yahoo Finance"
            linhas.append(f"   ⚠ Cotação direta parada há {atraso:.0f} min. {origem}: "
                          f"{brl(preco)} (usado na nota)")
    if tur:
        spread = (tur["venda"] / com["venda"] - 1) * 100 if com else 0
        linhas.append(f"   Turismo   {brl(tur['venda'])} ({spread:.1f}% acima do comercial)")
    linhas += [
        f"   90 dias: mín {brl(a.minima_90d)} · máx {brl(a.maxima_90d)} · média 30d {brl(a.media_30d)}",
        f"   Faixa provável em 7 dias: {brl(a.faixa_7d[0])} a {brl(a.faixa_7d[1])}",
        *[f"   • {x}" for x in a.motivos],
    ]
    return "\n".join(linhas)


def ultimas_cotacoes():
    saida = {}
    for par in PARES:
        df = db.ler_cotacoes(par)
        if df.empty:  # ex.: turismo sem dados porque a AwesomeAPI está recusando
            continue
        c = df.iloc[-1].to_dict()
        c["data_hora"] = str(c["data_hora"])
        saida[par] = c
    return saida


def status():
    try:
        atuais, _ = coletar(silencioso=True)
    except requests.RequestException as e:
        print(f"Sem conexão ({e.__class__.__name__}); usando o último dado salvo.\n")
        atuais = ultimas_cotacoes()

    for moeda in MOEDAS:
        print(texto_moeda(moeda, analisar_agora(moeda, atuais), atuais), "\n")

    cruz = atuais.get(PAR_CRUZADO)
    if cruz:
        print(f"Euro em dólares: US$ {cruz['venda']:.4f} ({cruz['variacao']:+.2f}% hoje)")
    d = euro_derivado(atuais)
    if d and d[1] > ATRASO_MAX_MIN:
        print(f"⚠ A cotação direta do euro está parada há {d[1]:.0f} min. "
              f"Pelo dólar, o euro vale agora {brl(d[0])}.")

    df_n = db.ler_noticias(dias=2)
    df_n = df_n[(df_n["pontuacao"] != 0) | (df_n["pontuacao_usd"] != 0)].head(10)
    if not df_n.empty:
        print("\nNotícias que mexem no câmbio (€ euro · $ dólar):")
        for _, n in df_n.iterrows():
            seta = lambda v: "▲" if v > 0 else "▼" if v < 0 else "·"
            print(f"  €{seta(n['pontuacao'])} ${seta(n['pontuacao_usd'])}  {n['titulo'][:88]}  [{n['termos']}]")
    print("\n(▲ = pressiona a moeda para cima · ▼ = para baixo. Não é recomendação financeira.)")


# ------------------------------------------------------------------ alertas

def notificar(titulo, mensagem):
    print(f"\n🔔 {titulo}\n{mensagem}\n")
    if TELEGRAM_TOKEN and TELEGRAM_CHAT_ID:
        try:
            requests.post(
                f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
                data={"chat_id": TELEGRAM_CHAT_ID, "text": f"{titulo}\n\n{mensagem}"},
                timeout=15,
            )
        except requests.RequestException as e:
            print(f"(Falha ao enviar no Telegram: {e})")
    if sys.platform == "win32" and NOTIFICAR_WINDOWS:
        _notificacao_windows(titulo[:60], mensagem[:240])


def _notificacao_windows(titulo, texto):
    esc = lambda t: t.replace("'", "''")
    script = (
        "Add-Type -AssemblyName System.Windows.Forms;"
        "$n=New-Object System.Windows.Forms.NotifyIcon;"
        "$n.Icon=[System.Drawing.SystemIcons]::Information;$n.Visible=$true;"
        f"$n.ShowBalloonTip(10000,'{esc(titulo)}','{esc(texto)}','Info');"
        "Start-Sleep 11;$n.Dispose()"
    )
    subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def ciclo(estado):
    atuais, novas_fortes = coletar(silencioso=True)
    hora = datetime.now().strftime("%d/%m %H:%M")

    avisos = []  # tudo o que mudou neste ciclo vira UMA notificação
    for moeda, m in MOEDAS.items():
        a = analisar_agora(moeda, atuais)
        preco, derivado, _ = preco_vigente(moeda, atuais)
        print(f"[{hora}] {m['nome']:<6} {brl(preco)}{' (derivado)' if derivado else ''}  nota {a.nota:.0f}  {a.recomendacao}",
              flush=True)

        anterior = db.ultimo_sinal(m["par"])
        if anterior is None or anterior[3] != a.recomendacao:
            db.salvar_sinal(m["par"], preco, a.nota, a.recomendacao, " | ".join(a.motivos))
            if anterior is not None:
                avisos.append((f"{a.emoji} {m['nome']}: {a.recomendacao.split(':')[0]}",
                               f"{m['nome']} {brl(preco)} · nota {a.nota:.0f}: {a.recomendacao}"))

        alvo = PRECO_ALVO.get(moeda)
        chave = f"alvo_{moeda}"
        if alvo and preco <= alvo and not estado.get(chave):
            avisos.append((f"🎯 {m['nome']} no alvo", f"{m['nome']} {brl(preco)} (alvo {brl(alvo)})"))
            estado[chave] = True
        elif alvo and preco > alvo * 1.005:
            estado[chave] = False

    ultimo = estado.get("ultimo_aviso_noticias", 0)
    if novas_fortes and time.time() - ultimo >= INTERVALO_AVISO_NOTICIAS_MIN * 60:
        estado["ultimo_aviso_noticias"] = time.time()
        linhas = []
        for n in novas_fortes[:3]:
            efeitos = " ".join(f"{s}{'▲' if v > 0 else '▼'}" for s, v in (("€", n["pontuacao"]), ("$", n["pontuacao_usd"])) if v)
            linhas.append(f"{efeitos} {n['titulo']}")
        if len(novas_fortes) > 3:
            linhas.append(f"e mais {len(novas_fortes) - 3}")
        avisos.append((f"📰 {len(novas_fortes)} notícia{'s' if len(novas_fortes) > 1 else ''} forte{'s' if len(novas_fortes) > 1 else ''}",
                       "\n".join(linhas)))

    if avisos:
        titulo = avisos[0][0] if len(avisos) == 1 else " · ".join(t for t, _ in avisos)
        notificar(titulo, "\n".join(txt for _, txt in avisos))


def monitorar():
    print(f"Monitorando euro e dólar a cada {INTERVALO_MIN} min. Ctrl+C para parar.")
    estado = {}
    while True:
        try:
            ciclo(estado)
        except requests.RequestException as e:
            print(f"Falha de rede: {e.__class__.__name__}. Tento de novo no próximo ciclo.")
        except Exception as e:
            print(f"Erro: {e!r}")
        time.sleep(INTERVALO_MIN * 60)


def validar():
    for moeda, m in MOEDAS.items():
        df, resumo = analise.validar(db.ler_cotacoes(m["par"]))
        if resumo is None:
            print("Histórico insuficiente. Rode `python bot.py coletar`.")
            return
        print(f"=== {m['nome']} ({len(df)} dias testados, só a parte técnica) ===")
        print(resumo.to_string())
        corr = df["nota"].corr(df["var_futura_%"])
        print(f"Correlação nota × variação nos 15 dias seguintes: {corr:+.2f}\n")
    print("var_media_15d = quanto a moeda andou nos 15 dias seguintes ao sinal (%)")
    print("comprar_foi_melhor = % das vezes em que comprar no dia saiu mais barato que a média dos 15 dias seguintes")


def painel():
    subprocess.run([sys.executable, str(__import__("pathlib").Path(__file__).with_name("servidor.py"))])


if __name__ == "__main__":
    comandos = {"coletar": coletar, "status": status, "monitorar": monitorar,
                "validar": validar, "painel": painel}
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd not in comandos:
        print(__doc__)
        sys.exit(1)
    comandos[cmd]()
