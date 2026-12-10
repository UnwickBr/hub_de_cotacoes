"use strict";
document.documentElement.classList.add("js");   // sem JS, as seções ficam visíveis

/* ============================================================ estado e utilidades */
const E = { d: null, moeda: "EUR", par: null, parMerc: null, dias: 90, diasRel: 90, base: "BRL", diasVal: 90,
            filtro: "efeito", busca: "", primeira: true, parIntra: null, horas: 6, minutos: 5, intra: null };
const C = { ouro: "#dcc28a", fg: "#f2efe8", fg60: "rgba(242,239,232,.6)", fg40: "rgba(242,239,232,.4)",
            linha: "rgba(242,239,232,.07)", up: "#ff7d6e", down: "#62d29c", mid: "#f0b44c", suave: "#9fe0bd",
            azul: "#8fb3ff" };
const SEM_MOV = matchMedia("(prefers-reduced-motion: reduce)").matches;
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];

const fmt = (v, c = 4) => v == null || Number.isNaN(v) ? "—" :
  v.toLocaleString("pt-BR", { minimumFractionDigits: c, maximumFractionDigits: c });
const pct = (v, c = 1) => v == null ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + fmt(Math.abs(v), c) + "%";
const sinal = (v, c = 2) => (v > 0 ? "+" : v < 0 ? "−" : "") + fmt(Math.abs(v), c);
const cls = (v, lim = 0.05) => v > lim ? "sobe" : v < -lim ? "cai" : "";
const dBR = (s) => s ? `${s.slice(8, 10)}/${s.slice(5, 7)}` : "";
const dhBR = (s) => s ? `${dBR(s)} ${s.slice(11, 16)}` : "";
const esc = (t) => String(t ?? "").replace(/[&<>"']/g,
  (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const corNota = (n) => n >= 70 ? C.down : n >= 55 ? C.suave : n >= 42 ? C.mid : C.up;
const ultimos = (a, n) => a.slice(Math.max(0, a.length - n));
const easeOut = (t) => 1 - Math.pow(1 - t, 3);
const cap = (t) => t.charAt(0).toUpperCase() + t.slice(1);
const marcasX = () => innerWidth < 640 ? 4 : 8;            // menos datas no eixo em telas estreitas

const M = () => E.d.moedas[E.moeda];                       // moeda escolhida
const prefixo = (par) => par === E.d.par_cruzado ? "US$" : "R$";
const din = (par, v, c = 4) => v == null ? "—" : `${prefixo(par)} ${fmt(v, c)}`;
const nomeMin = () => M().nome.toLowerCase();               // "euro" | "dólar"
const derivadoAtivo = (par) => { const m = M(); return m.derivado && par === m.par; };
const precoDe = (par) => derivadoAtivo(par) ? M().preco : E.d.pares[par].venda;
const tituloRec = (t) => { const [a] = t.split(":"); return cap(a.toLowerCase()); };

function animar(dur, passo, atraso = 0) {
  if (SEM_MOV) { passo(1); return; }
  setTimeout(() => {
    const t0 = performance.now();
    requestAnimationFrame(function f(agora) {
      const t = Math.min(1, Math.max(0, (agora - t0) / dur));  // o rAF pode chegar antes de t0
      passo(easeOut(t));
      if (t < 1) requestAnimationFrame(f);
    });
  }, atraso);
}

/* ============================================================ Plotly: tema */
const BASE = {
  paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)", separators: ",.",
  font: { color: C.fg60, family: "Inter Tight, Segoe UI, sans-serif", size: 11.5 },
  margin: { l: 48, r: 8, t: 8, b: 30 }, showlegend: false, bargap: 0.18,
  xaxis: { gridcolor: C.linha, zeroline: false, linecolor: "rgba(0,0,0,0)", tickcolor: "rgba(0,0,0,0)",
           tickfont: { family: "JetBrains Mono, monospace", size: 10, color: C.fg40 },
           showspikes: false },  // a caixa da dica já mostra a data; a linha vertical só poluía
  yaxis: { gridcolor: C.linha, zeroline: false, linecolor: "rgba(0,0,0,0)",
           tickfont: { family: "JetBrains Mono, monospace", size: 10, color: C.fg40 } },
  hoverlabel: { bgcolor: "#15181d", bordercolor: "rgba(242,239,232,.16)",
                font: { color: C.fg, family: "Inter Tight, sans-serif", size: 12.5 } },
};
const CONF = { displayModeBar: false, responsive: true, locale: "pt-BR" };
const MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"];
function registrarLocale() {
  if (!window.Plotly || registrarLocale.ok) return;
  Plotly.register({ moduleType: "locale", name: "pt-BR", dictionary: {}, format: {
    days: ["domingo", "segunda", "terça", "quarta", "quinta", "sexta", "sábado"],
    shortDays: ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"],
    months: MESES, shortMonths: MESES.map((m) => m.slice(0, 3)),
    date: "%d/%m/%Y", decimal: ",", thousands: ".", grouping: [3], currency: ["R$ ", ""],
  } });
  registrarLocale.ok = true;
}
// tela de toque: sem zoom por arrasto, para o dedo rolar a página em vez de prender no gráfico
const TOQUE = matchMedia("(pointer: coarse)").matches;
function lay(extra = {}) {
  const l = structuredClone(BASE);
  for (const [k, v] of Object.entries(extra)) {
    l[k] = (v && typeof v === "object" && !Array.isArray(v) && l[k]) ? { ...l[k], ...v } : v;
  }
  if (TOQUE) {
    l.dragmode = false;
    for (const k of Object.keys(l)) if (/^[xy]axis\d*$/.test(k)) l[k] = { ...l[k], fixedrange: true };
  }
  return l;
}
const plot = (id, tr, l) => { if (!window.Plotly) return; registrarLocale(); Plotly.react(id, tr, lay(l), CONF); };

// como cada fator da nota aparece no texto
const FATOR = {
  "Preço barato (90d)": { rot: "Preço vs. 90 dias", pos: "o preço baixo em relação aos últimos 90 dias", neg: "o preço alto em relação aos últimos 90 dias" },
  "Tendência da semana": { rot: "Tendência da semana", pos: "a alta da última semana", neg: "a queda da última semana" },
  "RSI (reversão)": { rot: "RSI (reversão)", pos: "o RSI baixo (caiu rápido demais e tende a repicar)", neg: "o RSI alto (subiu rápido demais e tende a corrigir)" },
  "Notícias": { rot: "Notícias", pos: "o noticiário, que aponta alta", neg: "o noticiário, que aponta queda" },
};

/* ============================================================ carga */
async function carregar() {
  try {
    const r = await fetch("/api/painel", { cache: "no-store" });
    const d = await r.json();
    if (!r.ok) throw new Error(d.erro || r.statusText);
    E.d = d;
    if (!E.par) { E.par = M().par; E.parMerc = E.par; E.parIntra = E.par; }
    render();
    if (!E.intra) carregarIntra();
    E.primeira = false;
  } catch (e) {
    aviso(`Não consegui carregar os dados: ${e.message}`, 6000);
    $("#ao-vivo").classList.add("erro");
  }
}

async function atualizar() {
  const b = $("#btn-atualizar");
  b.disabled = true; b.querySelector(".btn-txt").textContent = "Atualizando";
  try {
    const r = await (await fetch("/api/atualizar", { method: "POST" })).json();
    await carregar();
    aviso(r.erro ? `A coleta falhou: ${r.erro}` : `Atualizado às ${r.quando.slice(-5)}`);
  } catch { aviso("Sem conexão com o servidor do bot."); }
  finally { b.disabled = false; b.querySelector(".btn-txt").textContent = "Atualizar"; }
}

let avisoTimer;
function aviso(txt, ms = 3200) {
  const a = $("#aviso"); a.textContent = txt; a.hidden = false;
  clearTimeout(avisoTimer); avisoTimer = setTimeout(() => { a.hidden = true; }, ms);
}

function render(trocou = false) {
  renderStatus(); renderSegs(); renderHero(trocou); renderRec(trocou); renderFaixa();
  renderMoedas(); renderAnalise(); renderMercado(); renderNoticias(); renderHistorico();
}

function trocarMoeda(mo) {
  if (mo === E.moeda || !E.d.moedas[mo]) return;
  E.moeda = mo; E.par = M().par; E.parMerc = E.par; E.parIntra = E.par;
  render(true);
  carregarIntra();
}

function trocarPar(par) {
  if (par === E.par) return;
  E.par = par;
  renderSegs(); renderHero(true); renderFaixa(); renderDist(); renderRsi(); renderDistMedia();
}

/* ============================================================ topo */
function renderStatus() {
  const c = E.d.ultima_coleta || {};
  const maisNovo = Object.values(E.d.pares).map((p) => p.data_hora).sort().pop();
  const el = $("#ao-vivo");
  el.classList.toggle("erro", !!c.erro);
  el.querySelector("span").textContent = c.erro ? "COLETA FALHOU" : `AO VIVO · ${maisNovo.slice(11, 16)}`;
  el.title = c.erro ? c.erro : `Cotação mais recente ${dhBR(maisNovo)} · última coleta ${c.quando || "—"}`;
}

function renderSegs() {
  $("#seg-moeda").innerHTML = Object.entries(E.d.moedas).map(([mo, m]) =>
    `<button type="button" data-moeda="${mo}" class="${mo === E.moeda ? "ativo" : ""}" aria-pressed="${mo === E.moeda}">
      <i>${mo === "EUR" ? "€" : "$"}</i><span>${esc(m.nome)}</span></button>`).join("");
  const m = M();
  const btn = (par, rot, alvo) => `<button type="button" data-${alvo}="${par}" class="${(alvo === "par" ? E.par : E.parMerc) === par ? "ativo" : ""}">${rot}</button>`;
  const tur = m.turismo && E.d.pares[m.turismo];   // pode faltar se a fonte do turismo estiver fora
  $("#seg-par-hero").innerHTML = btn(m.par, "Comercial", "par") + (tur ? btn(m.turismo, "Turismo", "par") : "");
  $("#seg-par").innerHTML = btn(m.par, "Comercial", "merc") + (tur ? btn(m.turismo, "Turismo", "merc") : "") +
    btn(E.d.par_cruzado, "Euro em US$", "merc");
  const bi = (par, rot) => `<button type="button" data-intra="${par}" class="${E.parIntra === par ? "ativo" : ""}">${rot}</button>`;
  $("#seg-par-intra").innerHTML = bi(m.par, "Comercial") + (tur ? bi(m.turismo, "Turismo") : "") + bi(E.d.par_cruzado, "Euro em US$");
}

/* ============================================================ hero */
function renderHero(trocou = false) {
  const p = E.d.pares[E.par], m = M();
  const tipo = E.par === m.turismo ? "TURISMO" : "COMERCIAL";
  $("#hero-eyebrow").textContent = `${E.moeda} / BRL · ${tipo} · VENDA`;

  const pc = p.percentil_90d;
  const valor = pc >= 80 ? "caro" : pc <= 20 ? "barato" : pc >= 60 ? "um pouco caro" : pc <= 40 ? "um pouco barato" : "no meio da faixa";
  const v7 = p.var_7d ?? 0;
  const rumo = v7 > 0.5 ? "e subindo." : v7 < -0.5 ? "e caindo." : "e andando de lado.";
  $("#h1-a").innerHTML = `O ${nomeMin()} está <em>${valor}</em>`;
  $("#h1-b").textContent = rumo;

  const alvo = precoDe(E.par);
  const el = $("#preco");
  if (E.primeira || trocou) {
    const de = trocou && E._ultimoPreco ? E._ultimoPreco : alvo * 0.96;
    animar(trocou ? 700 : 1600, (t) => { el.textContent = fmt(de + (alvo - de) * t); }, E.primeira ? 550 : 0);
  } else el.textContent = fmt(alvo);
  E._ultimoPreco = alvo;

  $("#chips").innerHTML = [
    [p.variacao_dia, "hoje", 2], [p.var_7d, "7 dias", 1], [p.var_30d, "30 dias", 1], [p.var_1a, "1 ano", 1],
  ].map(([v, r, c]) => `<span class="chip"><b class="${cls(v)}">${pct(v, c)}</b> ${r}</span>`).join("");

  const av = $("#aviso-derivado");
  if (derivadoAtivo(E.par)) {
    const usd = E.d.pares["USD-BRL"], cr = E.d.pares[E.d.par_cruzado];
    const horas = m.atraso_min >= 90 ? `${fmt(m.atraso_min / 60, 1)} h` : `${Math.round(m.atraso_min)} min`;
    av.innerHTML = `A cotação direta do ${nomeMin()} está parada há <b>${horas}</b> (último valor R$ ${fmt(p.venda)}, às ${p.data_hora.slice(11, 16)}). ` +
      (m.derivado === "yahoo"
        ? `O valor acima vem da fonte reserva, o <b>Yahoo Finance</b>.`
        : `O valor acima é calculado pelas outras duas moedas: <b>dólar R$ ${fmt(usd.venda)} × euro/dólar US$ ${fmt(cr.venda)}</b>.`);
    av.hidden = false;
  } else av.hidden = true;

  desenharCurva(trocou);
}

function desenharCurva(trocou) {
  const s = E.d.series[E.par];
  const usd = E.moeda === "USD";
  $("#topo").classList.toggle("usd", usd);
  $$(".cv-stop").forEach((st) => st.setAttribute("stop-color", usd ? C.azul : C.ouro));
  const bruto = s.preco.filter((v) => v != null);
  bruto[bruto.length - 1] = precoDe(E.par);
  // fundo decorativo: média de 3 dias para a linha não ficar serrilhada (os gráficos usam o dado real)
  const ys = bruto.map((_, i) => { const j = bruto.slice(Math.max(0, i - 1), i + 2); return j.reduce((a, b) => a + b, 0) / j.length; });
  ys[ys.length - 1] = bruto[bruto.length - 1];
  const min = Math.min(...ys), max = Math.max(...ys), faixa = max - min || 1;
  const X0 = 0, X1 = 880, Y0 = 120, Y1 = 340;                 // a curva termina antes da borda (máscara)
  const pts = ys.map((v, i) => [X0 + (X1 - X0) * i / (ys.length - 1), Y1 - (v - min) / faixa * (Y1 - Y0)]);
  const d = pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join("");
  $("#curva-linha").setAttribute("d", d);
  $("#curva-area").setAttribute("d", `${d}L${X1} 400L${X0} 400Z`);
  $("#curva-guias").innerHTML = [0.15, 0.5, 0.85].map((f) => {
    const y = Y1 - f * (Y1 - Y0);
    return `<line x1="0" x2="1000" y1="${y}" y2="${y}"/>`;
  }).join("");

  const [lx, ly] = pts[pts.length - 1];
  const ponto = $("#curva-ponto");
  ponto.style.left = `${lx / 10}%`; ponto.style.top = `${ly / 4}%`;

  const svg = $("#curva");
  if (!svg.querySelector("#curva-clip")) {
    svg.querySelector("defs").insertAdjacentHTML("beforeend",
      `<clipPath id="curva-clip"><rect id="curva-clip-r" x="0" y="0" width="0" height="400"/></clipPath>`);
    $("#curva-linha").setAttribute("clip-path", "url(#curva-clip)");
    $("#curva-area").setAttribute("clip-path", "url(#curva-clip)");
  }
  const r = $("#curva-clip-r");
  if (E.primeira || trocou) {
    ponto.classList.remove("on");
    $("#curva-area").style.opacity = trocou ? 1 : 0;
    animar(trocou ? 900 : 2200, (t) => {
      r.setAttribute("width", (t * 1000).toFixed(1));
      if (t >= 1) ponto.classList.add("on");
    }, E.primeira ? 350 : 0);
    requestAnimationFrame(() => { $("#curva-area").style.opacity = 1; });
  } else { r.setAttribute("width", "1000"); ponto.classList.add("on"); }
}

function renderRec(trocou = false) {
  const m = M(), r = m.recomendacao;
  const sub = r.texto.split(":").slice(1).join(":").trim();
  const cor = corNota(r.nota);
  $("#rec-titulo").textContent = tituloRec(r.texto) + ".";
  $("#rec-titulo").style.color = cor;
  $("#rec-sub").textContent = sub ? cap(sub) + "." :
    r.nota < 42 ? `O preço e a direção não favorecem comprar ${nomeMin()} agora.` : `Os sinais favorecem comprar ${nomeMin()} já.`;
  $("#rec-motivos").innerHTML = r.motivos.map((x) => `<li>${esc(x)}</li>`).join("");
  const item = (c) => `<li><span class="txt">${esc(c.texto)}</span><span class="regra">${esc(c.regra)}</span></li>`;
  $("#rec-plano").innerHTML = m.conselhos.plano.map(item).join("");
  $("#rec-dicas").innerHTML = m.conselhos.dicas.map(item).join("");
  $("#tab-dicas").innerHTML = `Dicas<span class="qtd">${m.conselhos.dicas.length}</span>`;
  $("#rec-faixa").textContent = `R$ ${fmt(r.faixa_7d[0], 2)} — R$ ${fmt(r.faixa_7d[1], 2)}`;
  $("#anel").setAttribute("aria-label", `Nota de compra do ${nomeMin()}: ${Math.round(r.nota)} de 100`);
  $(".rec-topo .micro").textContent = `Comprar ${nomeMin()} agora?`;

  const arco = $("#anel-arco");
  arco.style.stroke = cor;
  requestAnimationFrame(() => { arco.style.strokeDashoffset = (326.73 * (1 - r.nota / 100)).toFixed(2); });
  const n = $("#nota");
  if (E.primeira || trocou) animar(trocou ? 700 : 1400, (t) => { n.textContent = Math.round(r.nota * t); }, E.primeira ? 600 : 0);
  else n.textContent = Math.round(r.nota);
}

function renderFaixa() {
  const d = E.d, m = M(), p = d.pares[E.par];
  const outro = E.par === m.par ? m.turismo : m.par;
  const idx = m.indice_noticias;
  const media = p.media_30d, agora = precoDe(E.par);
  const itens = [
    outro && d.pares[outro]
      ? [outro === m.turismo ? `${m.nome} turismo` : `${m.nome} comercial`, din(outro, precoDe(outro)),
         outro === m.turismo ? pct(m.spread_turismo) : ""]
      : [`${m.nome} turismo`, "—", "sem dados agora"],
    ["Posição em 90 dias", `${fmt(p.percentil_90d, 0)}%`, "0% = mais barato"],
    ["Mín · máx 90 dias", `${fmt(p.min_90d, 2)} · ${fmt(p.max_90d, 2)}`, ""],
    ["Média 30 dias", din(E.par, media), pct((agora / media - 1) * 100)],
    ["Notícias sobre o " + nomeMin(), `<span class="${cls(idx, .15)}">${sinal(idx)}</span>`,
      idx > .15 ? "pressão de alta" : idx < -.15 ? "pressão de baixa" : "sem direção"],
  ];
  $("#faixa-numeros").innerHTML = itens.map(([dt, dd, sm], i) =>
    `<div class="${E.primeira ? "appear appear--stat" : ""}" style="--d:${(1.0 + i * .08).toFixed(2)}s"><dt>${dt}</dt><dd>${dd}${sm ? `<small>${sm}</small>` : ""}</dd></div>`).join("");
  ligarAppear($$("#faixa-numeros .appear"));
}

/* ============================================================ 00 moedas */
function spark(par, cor) {
  const ys = ultimos(E.d.series[par].preco, 90).filter((v) => v != null);
  const min = Math.min(...ys), max = Math.max(...ys), f = max - min || 1;
  const pts = ys.map((v, i) => `${(i / (ys.length - 1) * 100).toFixed(2)} ${(48 - (v - min) / f * 44).toFixed(2)}`);
  const d = "M" + pts.join("L");
  const id = "sg-" + par;
  return `<svg class="spark" viewBox="0 0 100 52" preserveAspectRatio="none" aria-hidden="true">
    <defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${cor}" stop-opacity=".22"/><stop offset="1" stop-color="${cor}" stop-opacity="0"/></linearGradient></defs>
    <path d="${d}L100 52L0 52Z" fill="url(#${id})"/><path class="l" d="${d}" stroke="${cor}"/></svg>`;
}

function renderMoedas() {
  const d = E.d, cr = d.pares[d.par_cruzado];
  const tiles = Object.entries(d.moedas).map(([mo, m]) => {
    const p = d.pares[m.par], r = m.recomendacao, ativo = mo === E.moeda;
    return `<button type="button" class="tile${ativo ? " ativo" : ""}" data-moeda="${mo}" aria-pressed="${ativo}">
      <div class="tile-topo"><span class="tile-moeda"><i>${mo === "EUR" ? "€" : "$"}</i>
        <span><b>${esc(m.nome)} em reais</b><small>${mo} / BRL · comercial</small></span></span>
        <span class="tile-ver">${ativo ? "Selecionado" : "Ver análise →"}</span></div>
      <div class="tile-preco"><small>R$</small>${fmt(m.preco)}</div>
      <div class="tile-chips"><span class="chip"><b class="${cls(p.variacao_dia)}">${pct(p.variacao_dia, 2)}</b> hoje</span>
        <span class="chip"><b class="${cls(p.var_7d)}">${pct(p.var_7d)}</b> 7 dias</span>
        <span class="chip"><b class="${cls(p.var_30d)}">${pct(p.var_30d)}</b> 30 dias</span></div>
      ${spark(m.par, mo === "EUR" ? C.ouro : C.azul)}
      <div class="tile-rodape"><span class="nota-pill"><span class="dot" style="background:${corNota(r.nota)}"></span>
        <span class="num">${Math.round(r.nota)}</span><span>${esc(tituloRec(r.texto))}</span></span>
        <span>${m.derivado ? `<span class="tile-alerta">${m.derivado === "yahoo" ? "valor do Yahoo" : "valor calculado"}</span>` : `atualizado ${p.data_hora.slice(11, 16)}`}</span></div>
    </button>`;
  });

  const eur = d.moedas.EUR, conta = d.pares["USD-BRL"].venda * cr.venda, direto = d.pares["EUR-BRL"].venda;
  const dif = (direto / conta - 1) * 100;
  const rodape = eur.derivado
    ? `<span><span class="tile-alerta">Euro direto parado.</span> Pela conta, vale <b>R$ ${fmt(conta)}</b></span>`
    : `<span>Dólar × euro/dólar = <b>R$ ${fmt(conta)}</b></span><span>${Math.abs(dif) < 0.15 ? "confere" : `${pct(dif, 2)} vs. direto`}</span>`;
  tiles.push(`<div class="tile">
      <div class="tile-topo"><span class="tile-moeda"><i class="duo">€/$</i>
        <span><b>Euro em dólares</b><small>EUR / USD · liga as três</small></span></span>
        <span class="tile-ver" style="color:var(--fg-40)">${cr.data_hora.slice(11, 16)}</span></div>
      <div class="tile-preco"><small>US$</small>${fmt(cr.venda)}</div>
      <div class="tile-chips"><span class="chip"><b class="${cls(cr.variacao_dia)}">${pct(cr.variacao_dia, 2)}</b> hoje</span>
        <span class="chip"><b class="${cls(cr.var_7d)}">${pct(cr.var_7d)}</b> 7 dias</span>
        <span class="chip"><b class="${cls(cr.var_30d)}">${pct(cr.var_30d)}</b> 30 dias</span></div>
      ${spark(d.par_cruzado, C.fg60)}
      <div class="tile-rodape">${rodape}</div>
    </div>`);
  $("#moedas-grade").innerHTML = tiles.join("");
  $$("#moedas-grade .tile").forEach((t, i) => {
    t.classList.add("revela"); t.style.setProperty("--rd", `${i * .08}s`);
    if (!E.primeira) t.classList.add("visto"); else observar(t);
  });
  renderValores();
  renderRelativo();
}

/* Valor das moedas: euro, dólar e real medidos na mesma base (reais, dólares ou euros) */
const SIMB = { BRL: "R$", USD: "US$", EUR: "€" };
const valorFmt = (base, v) => v == null ? "—" : `${SIMB[base]} ${fmt(v, 2)}`;

function renderValores() {
  const d = E.d, n = E.diasVal, base = E.base;
  // séries diárias alinhadas por data; o euro em reais de hoje usa o mesmo valor do topo
  const mapa = (par) => new Map(d.series[par].datas.map((dt, i) => [dt.slice(0, 10), d.series[par].preco[i]]));
  const eb = mapa("EUR-BRL"), ub = mapa("USD-BRL"), eu = mapa(d.par_cruzado);
  const datas = ultimos([...ub.keys()].filter((k) => eb.has(k) && eu.has(k)), n);
  const hoje = datas[datas.length - 1];
  if (d.moedas.EUR.derivado) eb.set(hoje, d.moedas.EUR.preco);
  const inv = (v) => v ? 1 / v : null;

  const defs = {
    BRL: { sub: "Quanto custa 1 euro e 1 dólar em reais.",
           linhas: [["Euro", C.ouro, (k) => eb.get(k), "y"], ["Dólar", C.azul, (k) => ub.get(k), "y"]] },
    USD: { sub: "Quanto vale 1 euro e 1 real em dólares. O real usa o eixo da direita.",
           linhas: [["Euro", C.ouro, (k) => eu.get(k), "y"], ["Real", C.down, (k) => inv(ub.get(k)), "y2"]] },
    EUR: { sub: "Quanto vale 1 dólar e 1 real em euros. O real usa o eixo da direita.",
           linhas: [["Dólar", C.azul, (k) => inv(eu.get(k)), "y"], ["Real", C.down, (k) => inv(eb.get(k)), "y2"]] },
  }[base];
  $("#valores-sub").textContent = defs.sub;

  const x = datas.map((k) => k + " 00:00");
  const tr = defs.linhas.map(([nome, cor, f, eixo]) => {
    const y = datas.map(f);
    return { x, y, yaxis: eixo, mode: "lines", name: nome, line: { color: cor, width: 2.2 },
             customdata: y.map((v) => valorFmt(base, v)), hovertemplate: `1 ${nome.toLowerCase()} = %{customdata}<extra></extra>` };
  });
  const eixo = (ys, cor, extra = {}) => {
    // 2 casas; em faixas estreitas o passo mínimo é 0,01 para não repetir rótulos (0,165 e 0,170 virariam 0,17)
    const v = ys.filter((a) => a != null), amp = Math.max(...v) - Math.min(...v);
    const passo = amp <= 0.06 ? { dtick: 0.01 } : amp <= 0.12 ? { dtick: 0.02 } : { nticks: 6 };
    return { tickprefix: SIMB[base] + " ", tickformat: ".2f", ...passo,
             tickfont: { family: "JetBrains Mono, monospace", size: 10, color: cor }, ...extra };
  };
  const doisEixos = defs.linhas.some((l) => l[3] === "y2");
  plot("g-valores", tr, {
    hovermode: "x unified", margin: { l: 64, r: doisEixos ? 64 : 8, t: 8, b: 30 },
    xaxis: { tickformat: n > 200 ? "%b %y" : "%d %b", hoverformat: "%d/%m/%Y", nticks: marcasX(), tickangle: 0 },
    yaxis: eixo(tr[0].y, doisEixos ? defs.linhas[0][1] : C.fg40),
    yaxis2: doisEixos ? eixo(tr[1].y, defs.linhas[1][1], { overlaying: "y", side: "right", showgrid: false, zeroline: false })
                      : { visible: false, overlaying: "y" },
  });
  $("#legenda-valores").innerHTML = tr.map((t, i) => {
    const ys = t.y.filter((v) => v != null), ult = ys[ys.length - 1], vr = (ult / ys[0] - 1) * 100;
    return `<span><i style="background:${defs.linhas[i][1]}"></i>1 ${defs.linhas[i][0].toLowerCase()} = ${valorFmt(base, ult)} <b class="${cls(vr)}">${pct(vr)}</b></span>`;
  }).join("") + `<span class="micro">no período · base: ${{ BRL: "1 real", USD: "1 dólar", EUR: "1 euro" }[base]}</span>`;

  // tabela de conversão com os valores de agora
  const EB = d.moedas.EUR.preco, UB = d.pares["USD-BRL"].venda, EU = d.pares[d.par_cruzado].venda;
  const em = { EUR: { BRL: EB, USD: EU, EUR: 1 }, USD: { BRL: UB, USD: 1, EUR: 1 / EU }, BRL: { BRL: 1, USD: 1 / UB, EUR: 1 / EB } };
  const nomes = { EUR: ["€", "1 euro"], USD: ["$", "1 dólar"], BRL: ["R$", "1 real"] };
  const cols = ["BRL", "USD", "EUR"];
  $("#tab-conv").innerHTML = `<tr><th></th>${cols.map((c) => `<th class="n">em ${{ BRL: "reais", USD: "dólares", EUR: "euros" }[c]}</th>`).join("")}</tr>` +
    ["EUR", "USD", "BRL"].map((lin) => `<tr><td><span class="moeda-tag">${nomes[lin][0]}</span>${nomes[lin][1]}</td>` +
      cols.map((c) => `<td class="n ${c === lin ? "mesma" : ""}">${c === lin ? "—" : valorFmt(c, em[lin][c])}</td>`).join("") + "</tr>").join("");
  $("#conv-nota").textContent = d.moedas.EUR.derivado
    ? (d.moedas.EUR.derivado === "yahoo" ? "Euro em reais pelo Yahoo Finance (a cotação direta está parada)."
                                         : "Euro em reais calculado pelo dólar × euro/dólar (a cotação direta está parada).")
    : "Valores de venda comercial. Turismo custa cerca de 7% a mais.";
}

function renderRelativo() {
  const d = E.d, n = E.diasRel;
  const linhas = [
    ["EUR-BRL", "Euro em reais", C.ouro, "solid"], ["USD-BRL", "Dólar em reais", C.azul, "solid"],
    [d.par_cruzado, "Euro em dólares", C.fg60, "dot"],
  ];
  const tr = linhas.map(([par, nome, cor, dash]) => {
    const s = d.series[par], x = ultimos(s.datas, n), y = ultimos(s.preco, n);
    const base = y.find((v) => v != null);
    const ys = y.map((v) => v == null ? null : (v / base - 1) * 100);
    return { x, y: ys, mode: "lines", name: nome, customdata: ys.map((v) => pct(v)),
             line: { color: cor, width: par === d.par_cruzado ? 1.6 : 2.2, dash },
             hovertemplate: `${nome}: %{customdata}<extra></extra>` };
  });
  plot("g-relativo", tr, {
    hovermode: "x unified", margin: { l: 42, r: 8, t: 8, b: 30 },
    yaxis: { ticksuffix: "%", zeroline: true, zerolinecolor: "rgba(242,239,232,.25)", nticks: 6 },
    xaxis: { tickformat: n > 200 ? "%b %y" : "%d %b", hoverformat: "%d/%m/%Y", nticks: marcasX(), tickangle: 0 },
  });
  const fim = tr.map((t) => t.y.filter((v) => v != null).pop());
  $("#legenda-relativo").innerHTML = linhas.map(([, nome, cor, dash], i) =>
    `<span><i style="background:${dash === "dot" ? `repeating-linear-gradient(90deg,${cor} 0 3px,transparent 3px 6px)` : cor}"></i>${nome} <b class="${cls(fim[i])}">${pct(fim[i])}</b></span>`).join("");
}

/* ============================================================ 01 análise */
function renderAnalise() {
  const m = M(), r = m.recomendacao, p = E.d.pares[m.par];
  $("#t-nota").textContent = Math.round(r.nota);
  const v7 = p.var_7d ?? 0, idx = m.indice_noticias;
  const comp = Object.entries(r.componentes);
  const melhor = comp.reduce((a, b) => (b[1] > a[1] ? b : a));
  const pior = comp.reduce((a, b) => (b[1] < a[1] ? b : a));
  $("#analise-lede").innerHTML =
    `Hoje o ${nomeMin()} comercial custa <b>R$ ${fmt(m.preco, 2)}</b>, mais caro que <b>${fmt(r.percentil_90d, 0)}%</b> dos dias dos últimos 90. ` +
    `Na última semana ele ${v7 >= 0 ? "subiu" : "caiu"} <b>${fmt(Math.abs(v7), 1)}%</b>, e as notícias ` +
    `${idx > .15 ? "empurram para <b>cima</b>" : idx < -.15 ? "empurram para <b>baixo</b>" : "estão <b>sem direção</b>"}. ` +
    (melhor[1] > 0 ? `O que mais favorece comprar agora é <b>${esc(FATOR[melhor[0]]?.pos ?? melhor[0])}</b>. ` : "") +
    (pior[1] < 0 ? `O que mais pesa contra é <b>${esc(FATOR[pior[0]]?.neg ?? pior[0])}</b>.` : "");

  const atual = [70, 55, 42, 0].findIndex((f) => r.nota >= f);
  $$(".escala li").forEach((li, i) => li.classList.toggle("atual", i === atual));

  $("#barras").innerHTML = comp.map(([nome, v]) => {
    const w = Math.min(Math.abs(v), 1) * 50;
    const lado = v >= 0 ? "left:50%" : "right:50%";
    return `<div class="barra-l"><span>${esc(FATOR[nome]?.rot ?? nome)}</span>
      <div class="barra-trilho"><i data-w="${w.toFixed(1)}" style="${lado};background:${v >= 0 ? C.down : C.up}"></i></div>
      <b class="${v > 0.02 ? "cai" : v < -0.02 ? "sobe" : ""}">${sinal(v)}</b></div>`;
  }).join("");
  if (!E.primeira) $$("#barras i").forEach((i) => { i.style.width = i.dataset.w + "%"; });

  renderDist(); renderRsi(); renderDistMedia();
}

function renderDist() {
  const p = E.d.pares[E.par], hoje = precoDe(E.par);
  plot("g-dist", [{
    type: "histogram", x: p.precos_90d, nbinsx: 16,
    marker: { color: "rgba(220,194,138,.28)", line: { color: "rgba(220,194,138,.7)", width: 1 } },
    hovertemplate: "R$ %{x}<br>%{y} dias<extra></extra>",
  }], {
    margin: { l: 28, r: 8, t: 22, b: 30 }, xaxis: { tickformat: ".2f", nticks: 5 }, yaxis: { nticks: 4 },
    shapes: [{ type: "line", x0: hoje, x1: hoje, yref: "paper", y0: 0, y1: 1, line: { color: C.fg, width: 1.5 } }],
    annotations: [{ x: hoje, yref: "paper", y: 1.1, text: `hoje ${fmt(hoje, 2)}`, showarrow: false,
                    font: { color: C.fg, size: 11, family: "JetBrains Mono, monospace" } }],
  });
}

function renderRsi() {
  const s = E.d.series[E.par];
  const x = ultimos(s.datas, 120), y = ultimos(s.rsi, 120);
  $("#rsi-valor").textContent = `hoje ${fmt(y[y.length - 1], 0)}`;
  plot("g-rsi", [{ x, y, mode: "lines", line: { color: C.ouro, width: 1.8, shape: "spline", smoothing: .6 },
                   hovertemplate: "%{x|%d/%m}: RSI %{y:.0f}<extra></extra>" }], {
    margin: { l: 28, r: 8, t: 8, b: 30 },
    yaxis: { range: [10, 90], tickvals: [30, 50, 70] }, xaxis: { tickformat: "%b", nticks: 4 },
    shapes: [
      { type: "rect", xref: "paper", x0: 0, x1: 1, y0: 70, y1: 90, fillcolor: "rgba(255,125,110,.07)", line: { width: 0 } },
      { type: "rect", xref: "paper", x0: 0, x1: 1, y0: 10, y1: 30, fillcolor: "rgba(98,210,156,.07)", line: { width: 0 } },
    ],
  });
}

function renderDistMedia() {
  const s = E.d.series[E.par];
  const n = 90, x = ultimos(s.datas, n), mm = ultimos(s.mm30, n);
  const y = ultimos(s.preco, n).map((v, i) => mm[i] ? (v / mm[i] - 1) * 100 : null);
  plot("g-dist-media", [{
    type: "bar", x, y, marker: { color: y.map((v) => v > 0 ? "rgba(255,125,110,.7)" : "rgba(98,210,156,.7)") },
    customdata: y.map((v) => pct(v)),
    hovertemplate: "%{x|%d/%m}: %{customdata} da média<extra></extra>",
  }], {
    margin: { l: 34, r: 8, t: 8, b: 30 }, bargap: .25,
    yaxis: { ticksuffix: "%", zeroline: true, zerolinecolor: "rgba(242,239,232,.25)", nticks: 5 },
    xaxis: { tickformat: "%b", nticks: 4 },
  });
}

/* ============================================================ 02 mercado */
function renderMercado() {
  const par = E.parMerc, cruz = par === E.d.par_cruzado;
  $("#t-mercado-a").textContent = cruz ? "Um ano de euro em dólares" : `Um ano de ${nomeMin()}`;
  const s = E.d.series[par], n = E.dias;
  const x = ultimos(s.datas, n), y = ultimos(s.preco, n).slice();
  // cotação direta parada: o último ponto usa o mesmo valor derivado do topo da página
  if (derivadoAtivo(par)) y[y.length - 1] = M().preco;
  const nh = M().nota_historica;
  const i0 = nh.datas.findIndex((dt) => dt >= x[0]);
  const comNota = !cruz && i0 >= 0;
  const nx = comNota ? nh.datas.slice(i0) : [], ny = comNota ? nh.nota.slice(i0) : [];
  // a barra de hoje mostra a nota completa (com notícias), a mesma do cartão de recomendação
  if (comNota && nx[nx.length - 1] === x[x.length - 1]) ny[ny.length - 1] = M().recomendacao.nota;
  const notaDoDia = new Map(nx.map((dt, i) => [dt, ny[i]]));
  const rotuloNota = (nt) => nt == null ? "" : ` · nota ${fmt(nt, 0)} (${tituloRec(nt >= 70 ? "comprar agora" : nt >= 55 ? "bom momento" : nt >= 42 ? "neutro" : "esperar")})`;
  const pf = prefixo(par);
  const corLinha = cruz ? C.fg : E.moeda === "USD" ? C.azul : C.ouro;

  const v = y.filter((a) => a != null);
  const ret = v.slice(1).map((a, i) => Math.log(a / v[i]));
  const media = ret.reduce((a, b) => a + b, 0) / ret.length;
  const vol = Math.sqrt(ret.reduce((a, b) => a + (b - media) ** 2, 0) / (ret.length - 1)) * Math.sqrt(252) * 100;
  const varP = (v[v.length - 1] / v[0] - 1) * 100;
  $("#periodo-numeros").innerHTML = [
    ["Mínima", din(par, Math.min(...v))], ["Máxima", din(par, Math.max(...v))],
    ["Variação no período", `<span class="${cls(varP)}">${pct(varP)}</span>`], ["Volatilidade anual", `${fmt(vol, 1)}%`],
  ].map(([a, b]) => `<div><dt>${a}</dt><dd>${b}</dd></div>`).join("");

  // dica em bloco: rótulos à esquerda, valores à direita (fonte mono + espaços fixos alinham as colunas)
  const casas = cruz ? 4 : 2;
  const p20 = ultimos(s.p20, n), p80 = ultimos(s.p80, n), mm = ultimos(s.mm30, n);
  const linha = (rot, val) => rot.padEnd(19, " ").replace(/ /g, " ") + val;
  const dica = x.map((dt, i) => {
    const nt = notaDoDia.get(dt);
    return [
      `<b>${linha("Preço", din(par, y[i], casas))}</b>`,
      linha("Média 30 dias", din(par, mm[i], casas)),
      linha("Caro acima de", din(par, p80[i], casas)),
      linha("Barato abaixo de", din(par, p20[i], casas)),
      nt == null ? "" : linha("Nota do dia", `${fmt(nt, 0)} · ${rotuloNota(nt).split("(")[1].replace(")", "")}`),
    ].filter(Boolean).join("<br>");
  });
  const tr = [
    { x, y: p20, mode: "lines", line: { color: "rgba(98,210,156,.75)", width: 1.2, dash: "dot" }, hoverinfo: "skip" },
    { x, y: p80, mode: "lines", fill: "tonexty", fillcolor: "rgba(242,239,232,.03)",
      line: { color: "rgba(255,125,110,.75)", width: 1.2, dash: "dot" }, hoverinfo: "skip" },
    { x, y: mm, mode: "lines", line: { color: C.fg40, width: 1.4 }, hoverinfo: "skip" },
    { x, y, mode: "lines", line: { color: corLinha, width: 2.4 },
      customdata: dica, hovertemplate: "%{customdata}<extra></extra>" },
    { x: [x[x.length - 1]], y: [y[y.length - 1]], mode: "markers", hoverinfo: "skip",
      marker: { size: 9, color: corLinha, line: { color: "#08090b", width: 3 } } },
  ];
  if (comNota) tr.push({ x: nx, y: ny, yaxis: "y2", type: "bar", marker: { color: ny.map(corNota), opacity: .85 },
                         hoverinfo: "skip" });  // a nota já aparece na dica do preço
  plot("g-principal", tr, {
    hovermode: "x unified", margin: { l: 60, r: 8, t: 10, b: 30 }, bargap: .2,
    hoverlabel: { font: { family: "JetBrains Mono, Consolas, monospace", size: 12, color: C.fg } },
    xaxis: { anchor: comNota ? "y2" : "y", tickformat: n > 200 ? "%b %y" : "%d %b", hoverformat: "%d/%m/%Y", nticks: marcasX(), tickangle: 0 },
    yaxis: { domain: comNota ? [0.32, 1] : [0, 1], tickprefix: pf + " ", tickformat: cruz ? ".3f" : ".2f", nticks: 6 },
    yaxis2: { domain: [0, 0.22], range: [0, 100], tickvals: [42, 70], gridcolor: "rgba(0,0,0,0)", visible: comNota,
              tickfont: { family: "JetBrains Mono, monospace", size: 10, color: C.fg40 } },
    shapes: comNota ? [42, 70].map((v2) => ({ type: "line", xref: "paper", x0: 0, x1: 1, yref: "y2", y0: v2, y1: v2,
      line: { color: corNota(v2), width: 1, dash: "dot" }, opacity: .45 })) : [],
  });
  $(".legenda .l-barra").parentElement.hidden = !comNota;
  $(".legenda .l-ouro").style.background = corLinha;
}


/* ============================================================ 03 ao vivo (minuto a minuto) */
let intraPedido = 0;
async function carregarIntra() {
  if (!E.parIntra) return;
  const id = ++intraPedido;   // ignora respostas atrasadas de um filtro anterior
  try {
    const r = await fetch(`/api/intraday?par=${E.parIntra}&horas=${E.horas}&min=${E.minutos}`, { cache: "no-store" });
    const d = await r.json();
    if (!r.ok) throw new Error(d.erro || r.statusText);
    if (id !== intraPedido) return;
    E.intra = d;
    renderIntra();
  } catch (e) { if (id === intraPedido) aviso(`Gráfico ao vivo: ${e.message}`, 5000); }
}

const hm = (s) => s ? s.slice(11, 16) : "";
// "09/12 14:13:03" -> milissegundos (só para comparar dois horários do mesmo período)
const msDe = (s) => { const [dm, h] = s.split(" "); const [dd, mm] = dm.split("/"); return Date.parse(`2000-${mm}-${dd}T${h}`); };

function renderIntra() {
  const d = E.intra; if (!d || d.par !== E.parIntra) return;
  const par = d.par, cruz = par === E.d.par_cruzado, pf = prefixo(par);
  const nome = cruz ? "euro em dólares" : nomeMin();
  $("#t-intra-a").textContent = cap(`o ${nome} ${d.horas <= 12 ? "de hoje" : "dos últimos dias"}`);
  // linha reserva: Yahoo Finance (fonte independente); sem ele, o euro calculado pelo dólar
  const dir = d.series.direto, calc = d.series.yahoo || d.series.calculado;
  const rotRes = d.series.yahoo ? "Yahoo" : "Calculado";
  const vazio = !dir && !calc;
  $("#intra-vazio").hidden = !vazio;
  $("#g-intra").hidden = vazio; $("#intra-legenda").hidden = vazio; $("#intra-numeros").hidden = vazio;
  if (vazio) { $("#intra-rodape").textContent = ""; return; }

  // cotação direta parada há mais de 45 min: os números de cima usam o euro calculado
  const parado = !!calc && (!dir || msDe(calc.resumo.atualizado) - msDe(dir.resumo.atualizado) > 45 * 60e3);
  const ref = parado ? calc : dir, rs = ref.resumo;
  const quatro = (v) => din(par, v, 4);
  const dt = (s) => `${dBR(s)} ${hm(s)}`;
  $("#intra-numeros").innerHTML = [
    ["Agora", `${quatro(rs.ultimo)}<small>${rs.atualizado}${parado ? ` · ${rotRes.toLowerCase()}` : ""}</small>`],
    ["No período", `<span class="${cls(rs.var, 0.01)}">${pct(rs.var, 3)}</span><small>desde ${quatro(rs.primeiro)}</small>`],
    ["Mínima", `${quatro(rs.min)}<small>${dt(rs.min_hora)}</small>`],
    ["Máxima", `${quatro(rs.max)}<small>${dt(rs.max_hora)}</small>`],
    ["Amplitude", `${pf} ${fmt(rs.max - rs.min, 4)}<small>${fmt((rs.max / rs.min - 1) * 100, 2)}% entre mín. e máx.</small>`],
  ].map(([a, b]) => `<div><dt>${a}</dt><dd>${b}</dd></div>`).join("");

  const cor = cruz ? C.fg : E.moeda === "USD" ? C.azul : C.ouro;
  const rgb = cruz ? "242,239,232" : E.moeda === "USD" ? "143,179,255" : "220,194,138";
  // dica enxuta: só o valor daquele momento (o horário já aparece no topo da caixa)
  const dicaDe = (s, titulo) => s.datas.map((x, i) =>
    s.fecha[i] == null ? "" : `${titulo}  <b>${quatro(s.fecha[i])}</b>`);

  // sem cotação por muito tempo (mercado parado, API sem dados): a linha é interrompida em vez de ligar os pontos
  const buracos = (s) => {
    if (!s) return s;
    const lim = Math.max(d.minutos * 3, 20) * 60e3, o = { datas: [], abre: [], max: [], min: [], fecha: [], resumo: s.resumo };
    s.datas.forEach((x, i) => {
      if (i && Date.parse(x.replace(" ", "T")) - Date.parse(s.datas[i - 1].replace(" ", "T")) > lim) {
        o.datas.push(s.datas[i - 1]); ["abre", "max", "min", "fecha"].forEach((k) => o[k].push(null));
      }
      o.datas.push(x); ["abre", "max", "min", "fecha"].forEach((k) => o[k].push(s[k][i]));
    });
    return o;
  };
  const dirB = buracos(dir), calcB = buracos(calc);
  const todos = [...(dir ? [...dir.min, ...dir.max] : []), ...(calc ? calc.fecha : [])];
  const lo = Math.min(...todos), hi = Math.max(...todos), folga = Math.max((hi - lo) * 0.08, lo * 0.0002);

  const tr = [];
  if (dir) {
    const dir = dirB;
    tr.push(
      // mínima→máxima de cada intervalo, como a sombra de um candle
      { x: dir.datas, base: dir.min, y: dir.max.map((v, i) => v == null ? null : Math.max(v - dir.min[i], lo * 0.00004)),
        type: "bar", width: d.minutos * 60e3 * 0.55, marker: { color: `rgba(${rgb},.22)` }, hoverinfo: "skip" },
      { x: dir.datas, y: dir.fecha, mode: dir.datas.length < 40 ? "lines+markers" : "lines",
        line: { color: cor, width: 2.2 }, marker: { size: 4, color: cor },
        customdata: dicaDe(dir, calc ? "Direto".padEnd(9, " ") : "Valor"), hovertemplate: "%{customdata}<extra></extra>" },
    );
  }
  if (calc) {
    tr.push({ x: calcB.datas, y: calcB.fecha, mode: "lines", line: { color: C.fg60, width: 1.6, dash: "dash" },
              customdata: dicaDe(calcB, rotRes.padEnd(9, " ")), hovertemplate: "%{customdata}<extra></extra>" });
  }
  tr.push({ x: [ref.datas[ref.datas.length - 1]], y: [ref.fecha[ref.fecha.length - 1]], mode: "markers", hoverinfo: "skip",
            marker: { size: 9, color: parado ? C.fg60 : cor, line: { color: "#08090b", width: 3 } } });
  // barras: variação de cada intervalo (vermelho = ficou mais caro, verde = mais barato)
  const limBuraco = Math.max(d.minutos * 3, 20) * 60e3, tsx = (x) => Date.parse(x.replace(" ", "T"));
  const vars = ref.fecha.map((f, i) => i && tsx(ref.datas[i]) - tsx(ref.datas[i - 1]) > limBuraco ? null
    : (f / (i ? ref.fecha[i - 1] : ref.abre[i]) - 1) * 100);
  tr.push({ x: ref.datas, y: vars, yaxis: "y2", type: "bar", hoverinfo: "skip", width: d.minutos * 60e3 * 0.7,
            marker: { color: vars.map((v) => v > 0 ? C.up : v < 0 ? C.down : C.fg40), opacity: .8 } });

  const amp = Math.max(...vars.filter((v) => v != null).map(Math.abs), 0.005);
  plot("g-intra", tr, {
    hovermode: "x unified", margin: { l: 76, r: 8, t: 10, b: 30 }, bargap: .25,
    hoverlabel: { font: { family: "JetBrains Mono, Consolas, monospace", size: 12, color: C.fg } },
    xaxis: { anchor: "y2", type: "date", tickformat: d.horas > 24 ? "%d/%m %Hh" : "%H:%M", hoverformat: d.horas > 24 ? "%d/%m %H:%M" : "%H:%M",
             nticks: marcasX(), tickangle: 0 },
    yaxis: { domain: [0.26, 1], range: [lo - folga, hi + folga], tickprefix: pf + " ", tickformat: ".4f", nticks: 7 },
    yaxis2: { domain: [0, 0.18], range: [-amp * 1.15, amp * 1.15], tickvals: [0], ticktext: ["0%"], gridcolor: "rgba(0,0,0,0)",
              zeroline: true, zerolinecolor: C.linha, tickfont: { family: "JetBrains Mono, monospace", size: 10, color: C.fg40 } },
    shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, yref: "y", y0: rs.primeiro, y1: rs.primeiro,
               line: { color: C.fg40, width: 1, dash: "dot" } }],
  });
  $("#intra-cor").style.background = cor;
  $("#intra-leg-calc").hidden = !calc;
  $("#intra-leg-calc-txt").textContent = d.series.yahoo ? "Yahoo Finance (fonte reserva, preço médio)" : "Euro calculado (dólar × euro em dólares)";
  const pts = (dir ? dir.resumo.ticks : 0) + (calc ? calc.resumo.ticks : 0);
  $("#intra-rodape").innerHTML = [
    parado ? `<b>A cotação direta (EUR-BRL) não atualiza desde ${d.ultimo_direto ? `${d.ultimo_direto.quando}, quando estava em ${quatro(d.ultimo_direto.valor)}` : "o início do período"}. Os números acima usam ${d.series.yahoo ? "o Yahoo Finance" : "o euro calculado"}.</b>` : "",
    `${fmt(pts, 0)} cotações gravadas no período`,
    `agrupadas a cada ${d.minutos === 60 ? "1 hora" : d.minutos + " min"}`,
    `atualiza sozinho a cada minuto${d.coleta && d.coleta.quando ? ` (última leitura ${d.coleta.quando})` : ""}`,
  ].filter(Boolean).join(" · ");
}

/* ============================================================ 04 notícias */
const colNot = () => E.moeda === "EUR" ? "eur" : "usd";

function renderNoticias() {
  const m = M(), idx = m.indice_noticias, nome = nomeMin();
  const n = $("#termo-num");
  n.textContent = sinal(idx);
  n.className = `termo-num ${cls(idx, .15)}`;
  $(".termometro .micro").textContent = `Índice das notícias · ${nome} · 4 dias`;
  $("#termo-frase").textContent = idx > .15 ? `Em ${m.n_noticias} manchetes recentes, o saldo aponta para o ${nome} subindo.`
    : idx < -.15 ? `Em ${m.n_noticias} manchetes recentes, o saldo aponta para o ${nome} caindo.`
    : `Em ${m.n_noticias} manchetes recentes, as forças se equilibram.`;
  $("#regua-cai").textContent = `${nome} cai`; $("#regua-sobe").textContent = `${nome} sobe`;
  $("#f-alta").textContent = `${m.nome} sobe`; $("#f-baixa").textContent = `${m.nome} cai`;
  requestAnimationFrame(() => { $("#termo-marca").style.left = `${((idx + 1) / 2) * 100}%`; });

  const sd = m.sentimento_diario, x = sd.map((a) => dBR(a.dia));
  plot("g-sent", [
    { type: "bar", x, y: sd.map((a) => a.alta), marker: { color: "rgba(255,125,110,.8)" }, hovertemplate: "%{y} de alta<extra></extra>" },
    { type: "bar", x, y: sd.map((a) => -a.baixa), customdata: sd.map((a) => a.baixa), marker: { color: "rgba(98,210,156,.8)" },
      hovertemplate: "%{customdata} de queda<extra></extra>" },
    { type: "scatter", mode: "lines+markers", x, y: sd.map((a) => a.saldo), line: { color: C.ouro, width: 1.8 },
      marker: { size: 6, color: C.ouro }, customdata: sd.map((a) => sinal(a.saldo, 1)),
      hovertemplate: "saldo %{customdata} pontos<extra></extra>" },
  ], {
    barmode: "relative", hovermode: "x unified", margin: { l: 30, r: 8, t: 8, b: 26 },
    yaxis: { zeroline: true, zerolinecolor: "rgba(242,239,232,.25)", nticks: 5 },
  });
  renderLista();
}

function renderLista() {
  const todas = E.d.noticias, q = E.busca.trim().toLowerCase(), col = colNot();
  const lista = todas.filter((n) => {
    if (E.filtro === "efeito" && !n[col]) return false;
    if (E.filtro === "alta" && !(n[col] > 0)) return false;
    if (E.filtro === "baixa" && !(n[col] < 0)) return false;
    return !q || n.titulo.toLowerCase().includes(q) || (n.fonte || "").toLowerCase().includes(q);
  });
  const comEfeito = todas.filter((n) => n[col]).length;
  $("#not-cont").textContent = `${lista.length} de ${todas.length} notícias · ${comEfeito} mexem no ${nomeMin()}`;
  const seta = (v) => v > 0 ? `<svg viewBox="0 0 8 8"><path d="M4 0 8 7H0z"/></svg>` : `<svg viewBox="0 0 8 8"><path d="M4 8 0 1h8z"/></svg>`;
  const selo = (nome, v) => !v ? "" : `<span class="selo ${v > 0 ? "alta" : "baixa"}">${seta(v)}${nome}</span>`;
  $("#lista-not").innerHTML = lista.length ? lista.map((n) => {
    const selos = (selo("euro", n.eur) + selo("dólar", n.usd)) || `<span class="selo neutra">neutra</span>`;
    const href = /^https?:\/\//.test(n.link) ? esc(n.link) : "#";
    return `<a class="noticia" href="${href}" target="_blank" rel="noopener noreferrer">
      <span class="tit">${esc(n.titulo)}</span>
      <span class="quando">${dhBR(n.quando)}</span>
      <span class="meta"><span class="selos">${selos}</span><span>${esc(n.fonte)}</span>${n.termos ? `<span>· ${esc(n.termos)}</span>` : ""}</span></a>`;
  }).join("") : `<div class="vazio">Nenhuma notícia com esse filtro.</div>`;
}

/* ============================================================ 04 histórico */
function renderHistorico() {
  const mo = M(), m = mo.mensal;
  $("#t-mensal").textContent = `Média mensal do ${nomeMin()} comercial`;
  const x = m.datas.map((d) => `${d.slice(5, 7)}/${d.slice(2, 4)}`);
  const lo = Math.min(...m.min.filter((v) => v != null)), hi = Math.max(...m.max.filter((v) => v != null));
  const ult = m.media.length - 1, cor = E.moeda === "USD" ? C.azul : C.ouro;
  const corFraca = E.moeda === "USD" ? "rgba(143,179,255,.22)" : "rgba(220,194,138,.22)";
  plot("g-mensal", [{
    type: "bar", x, y: m.media, marker: { color: m.media.map((_, i) => i === ult ? cor : corFraca) },
    error_y: { type: "data", symmetric: false, color: C.fg40, thickness: 1, width: 3,
               array: m.max.map((v, i) => v - m.media[i]), arrayminus: m.min.map((v, i) => m.media[i] - v) },
    customdata: m.min.map((v, i) => [v, m.max[i]]),
    hovertemplate: "média R$ %{y:.4f}<br>mín %{customdata[0]:.4f} · máx %{customdata[1]:.4f}<extra></extra>",
  }], { margin: { l: 48, r: 8, t: 8, b: 30 }, yaxis: { range: [lo * .985, hi * 1.01], tickformat: ".2f", nticks: 5 } });

  const v = mo.validacao;
  if (v) {
    $("#val-corr").textContent = `correlação ${sinal(v.correlacao)}`;
    $("#val-desc").textContent = `${v.dias} dias testados com o ${nomeMin()}, só com preço e tendência. O que ele fez nos 15 dias seguintes a cada sinal.`;
    const ordem = ["COMPRAR AGORA", "BOM MOMENTO", "NEUTRO", "ESPERAR"];
    const corF = { "COMPRAR AGORA": C.down, "BOM MOMENTO": C.suave, "NEUTRO": C.mid, "ESPERAR": C.up };
    const linhas = [...v.faixas].sort((a, b) => ordem.indexOf(a.faixa) - ordem.indexOf(b.faixa));
    $("#tab-val").innerHTML = `<tr><th>Sinal</th><th class="n">Dias</th><th class="n">${cap(nomeMin())} em 15 dias</th><th class="n">Comprar foi melhor</th></tr>` +
      linhas.map((l) => `<tr><td><span class="ponto" style="background:${corF[l.faixa]}"></span>${esc(cap(l.faixa.toLowerCase()))}</td>
        <td class="n">${l.dias}</td><td class="n">${pct(l.var_media_15d, 2)}</td><td class="n">${fmt(l.comprar_foi_melhor, 0)}%</td></tr>`).join("");
    plot("g-val", [{
      type: "scatter", mode: "markers", x: v.pontos.nota, y: v.pontos.var,
      marker: { color: v.pontos.nota.map(corNota), size: 5.5, opacity: .75 },
      customdata: v.pontos.datas.map((dt, i) => [dBR(dt), fmt(v.pontos.nota[i], 0), pct(v.pontos.var[i], 2)]),
      hovertemplate: `%{customdata[0]}: nota %{customdata[1]} → ${nomeMin()} %{customdata[2]} em 15d<extra></extra>`,
    }], {
      margin: { l: 36, r: 8, t: 16, b: 30 },
      xaxis: { range: [0, 100], title: { text: "nota no dia", font: { size: 11, color: C.fg40 } } },
      yaxis: { ticksuffix: "%", zeroline: true, zerolinecolor: "rgba(242,239,232,.25)" },
    });
  }

  const s = E.d.sinais;
  const nomePar = (p) => p === "USD-BRL" ? ["$", "Dólar"] : ["€", "Euro"];
  $("#sinais-cont").textContent = s.length ? `${s.length} registro${s.length > 1 ? "s" : ""}` : "";
  $("#tab-sinais").innerHTML = s.length
    ? `<tr><th>Quando</th><th>Moeda</th><th class="n">Cotação</th><th class="n">Nota</th><th>Sinal</th></tr>` +
      s.map((x) => `<tr><td>${dhBR(x.data_hora)}</td><td><span class="moeda-tag">${nomePar(x.par)[0]}</span>${nomePar(x.par)[1]}</td>
        <td class="n">${fmt(x.cotacao)}</td><td class="n">${fmt(x.nota, 0)}</td>
        <td><span class="ponto" style="background:${corNota(x.nota)}"></span>${esc(tituloRec(x.recomendacao))}</td></tr>`).join("")
    : `<tr><td class="vazio">Nenhum sinal ainda. Deixe o bot aberto para registrar a evolução.</td></tr>`;
}

/* ============================================================ movimento e navegação */
function ligarAppear(els) {
  els.forEach((el) => el.addEventListener("animationend", (e) => { if (e.target === el) el.classList.add("is-in"); }, { once: true }));
}
ligarAppear($$(".appear"));
requestAnimationFrame(() => requestAnimationFrame(() => {
  const rodando = $$(".appear").some((el) => (el.getAnimations ? el.getAnimations() : []).length);
  if (!rodando) $$(".appear").forEach((el) => el.classList.add("is-in"));
}));

const ioRevela = new IntersectionObserver((ents) => ents.forEach((e) => {
  if (!e.isIntersecting) return;
  ioRevela.unobserve(e.target);
  e.target.classList.add("visto");
  e.target.querySelectorAll(".barra-trilho i").forEach((i) => setTimeout(() => { i.style.width = i.dataset.w + "%"; }, 250));
  e.target.querySelectorAll(".js-plotly-plot").forEach((g) => window.Plotly && Plotly.Plots.resize(g));
}), { threshold: 0.15, rootMargin: "0px 0px -40px 0px" });
function observar(el) { if (!el.classList.contains("visto")) ioRevela.observe(el); }
$$(".secao").forEach((sec) => sec.querySelectorAll(".revela").forEach((el, i) => {
  el.style.setProperty("--rd", `${(i % 4) * 0.08}s`); observar(el);
}));

const ioNav = new IntersectionObserver((ents) => ents.forEach((e) => {
  if (e.isIntersecting) $$(".nav-links a").forEach((a) => a.classList.toggle("ativo", a.getAttribute("href") === `#${e.target.id}`));
}), { rootMargin: "-45% 0px -50% 0px" });
$$(".secao").forEach((s) => ioNav.observe(s));

/* ============================================================ eventos */
$("#btn-atualizar").addEventListener("click", atualizar);

/* menu do celular */
function menu(abrir) {
  const b = $("#btn-menu"), m = $("#menu-movel");
  abrir = abrir ?? m.hidden;
  m.hidden = !abrir;
  b.setAttribute("aria-expanded", abrir);
  b.setAttribute("aria-label", abrir ? "Fechar menu" : "Abrir menu");
}
$("#btn-menu").addEventListener("click", (ev) => { ev.stopPropagation(); menu(); });
$("#menu-movel").addEventListener("click", (ev) => { if (ev.target.closest("a")) menu(false); });
document.addEventListener("click", (ev) => { if (!$("#menu-movel").hidden && !ev.target.closest("#menu-movel")) menu(false); });
document.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && !$("#menu-movel").hidden) { menu(false); $("#btn-menu").focus(); } });
document.addEventListener("click", (ev) => {
  const mo = ev.target.closest("[data-moeda]");
  if (mo) {
    trocarMoeda(mo.dataset.moeda);
    if (mo.classList.contains("tile")) document.getElementById("topo").scrollIntoView({ behavior: SEM_MOV ? "auto" : "smooth" });
    return;
  }
  const b = ev.target.closest("[data-par]"); if (b) { trocarPar(b.dataset.par); return; }
  const bi = ev.target.closest("[data-intra]");
  if (bi) { E.parIntra = bi.dataset.intra; renderSegs(); carregarIntra(); return; }
  const mm = ev.target.closest("[data-merc]");
  if (mm) { E.parMerc = mm.dataset.merc; renderSegs(); renderMercado(); }
});
$("#seg-periodo").addEventListener("click", (ev) => {
  const b = ev.target.closest("button"); if (!b) return;
  E.dias = +b.dataset.d;
  $$("#seg-periodo button").forEach((x) => x.classList.toggle("ativo", x === b));
  renderMercado();
});
function abrirAba(tab) {
  $$(".rec-abas [role=tab]").forEach((t) => {
    const ativo = t === tab;
    t.classList.toggle("ativo", ativo);
    t.setAttribute("aria-selected", ativo);
    t.tabIndex = ativo ? 0 : -1;
    document.getElementById(t.getAttribute("aria-controls")).hidden = !ativo;
  });
}
$(".rec-abas").addEventListener("click", (ev) => { const t = ev.target.closest("[role=tab]"); if (t) abrirAba(t); });
$(".rec-abas").addEventListener("keydown", (ev) => {   // setas trocam de aba, como em qualquer tablist
  if (ev.key !== "ArrowLeft" && ev.key !== "ArrowRight") return;
  const abas = $$(".rec-abas [role=tab]"), i = abas.indexOf(document.activeElement);
  const prox = abas[(i + (ev.key === "ArrowRight" ? 1 : -1) + abas.length) % abas.length];
  abrirAba(prox); prox.focus();
});
$("#seg-base").addEventListener("click", (ev) => {
  const b = ev.target.closest("button"); if (!b) return;
  E.base = b.dataset.base;
  $$("#seg-base button").forEach((x) => x.classList.toggle("ativo", x === b));
  renderValores();
});
$("#seg-valores").addEventListener("click", (ev) => {
  const b = ev.target.closest("button"); if (!b) return;
  E.diasVal = +b.dataset.d;
  $$("#seg-valores button").forEach((x) => x.classList.toggle("ativo", x === b));
  renderValores();
});
$("#seg-relativo").addEventListener("click", (ev) => {
  const b = ev.target.closest("button"); if (!b) return;
  E.diasRel = +b.dataset.d;
  $$("#seg-relativo button").forEach((x) => x.classList.toggle("ativo", x === b));
  renderRelativo();
});
$("#seg-filtro").addEventListener("click", (ev) => {
  const b = ev.target.closest("button"); if (!b) return;
  E.filtro = b.dataset.f;
  $$("#seg-filtro button").forEach((x) => x.classList.toggle("ativo", x === b));
  renderLista();
});
$("#busca").addEventListener("input", (ev) => { E.busca = ev.target.value; renderLista(); });

for (const [sel, chave, attr] of [["#seg-janela", "horas", "h"], ["#seg-intervalo", "minutos", "m"]]) {
  $(sel).addEventListener("click", (ev) => {
    const b = ev.target.closest("button"); if (!b) return;
    E[chave] = +b.dataset[attr];
    $$(`${sel} button`).forEach((x) => x.classList.toggle("ativo", x === b));
    carregarIntra();
  });
}

carregar();
setInterval(carregar, 5 * 60 * 1000);
setInterval(() => { if (document.visibilityState === "visible") carregarIntra(); }, 60 * 1000);
