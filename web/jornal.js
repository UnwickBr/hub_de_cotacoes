"use strict";
/* Jornal de imigração (Espanha ou Portugal, pela URL). Capa, última hora, editorias e arquivo.
   O que vai para a capa sai do "peso" calculado no servidor por regras fixas. */

const SLUG = location.pathname.split("/").pop();
const PAIS = { espanha: "ES", portugal: "PT" }[SLUG] || "ES";
const NOME = { ES: "Espanha", PT: "Portugal" };
const S = { dados: null, dias: 7, tema: "", busca: "" };

const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const esc = (t) => String(t ?? "").replace(/[&<>"']/g,
  (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const semAcento = (t) => t.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const href = (u) => /^https?:\/\//.test(u) ? esc(u) : "#";
const data = (s) => new Date(s.replace(" ", "T"));
const hora = (s) => s.slice(11, 16);
const chaveDia = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

function relativo(s) {
  const min = Math.round((Date.now() - data(s)) / 60000);
  if (min < 1) return "agora";
  if (min < 60) return `há ${min} min`;
  const h = Math.round(min / 60);
  if (h < 24) return `há ${h} h`;
  const d = Math.round(h / 24);
  return d === 1 ? "ontem" : `há ${d} dias`;
}

/* ------------------------------------------------------------ carga */
async function carregar() {
  try {
    const r = await fetch(`/api/imigracao?pais=${PAIS}&dias=${S.dias}`, { cache: "no-store" });
    const d = await r.json();
    if (!r.ok) throw new Error(d.erro || r.statusText);
    S.dados = d;
    render();
  } catch (e) { aviso(`Não consegui carregar as notícias: ${e.message}`, 6000); }
}

async function atualizar() {
  const b = $("#btn-atualizar");
  b.disabled = true; b.textContent = "Atualizando…";
  try {
    const r = await (await fetch("/api/imigracao/atualizar", { method: "POST" })).json();
    await carregar();
    aviso(r.erro ? `Algumas fontes falharam: ${r.erro}` : `Atualizado às ${r.quando.slice(-5)}`);
  } catch { aviso("Sem conexão com o servidor do bot."); }
  finally { b.disabled = false; b.textContent = "Atualizar"; }
}

let avisoTimer;
function aviso(txt, ms = 3200) {
  const a = $("#aviso"); a.textContent = txt; a.hidden = false;
  clearTimeout(avisoTimer); avisoTimer = setTimeout(() => { a.hidden = true; }, ms);
}

/* ------------------------------------------------------------ peças */
// rótulo acima da manchete; dentro do bloco de um tema, mostra só os outros temas da matéria
const chapeu = (h, fora = "") => {
  if (!fora) return `<span class="chapeu">${esc(h.temas[0] || "Imigração")}</span>`;
  const outros = h.temas.filter((t) => t !== fora);
  return outros.length ? `<span class="chapeu">Também: ${esc(outros.join(", "))}</span>` : "";
};
const credito = (h, longo = false) => {
  const n = h.fontes.length;
  return `<div class="credito"><b>${esc(h.fonte)}</b><span>${longo ? `${hora(h.quando)} · ` : ""}${relativo(h.quando)}</span>` +
    (n > 1 ? `<span class="selo-n">${n} jornais</span>` : "") + `</div>`;
};
// foto da matéria (do Bing ou a imagem de capa do jornal); se não carregar, some sem deixar buraco
const foto = (h, classe = "foto") => h.imagem
  ? `<a class="${classe}" href="${href(h.link)}" target="_blank" rel="noopener noreferrer" tabindex="-1" aria-hidden="true">
      <img src="/img?u=${encodeURIComponent(h.imagem)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.parentElement.remove()"></a>` : "";
const materia = (h, tema = "") => `<article>${foto(h)}${chapeu(h, tema)}
  <h3 class="manchete"><a href="${href(h.link)}" target="_blank" rel="noopener noreferrer">${esc(h.titulo)}</a></h3>
  ${credito(h)}</article>`;

/* ------------------------------------------------------------ render */
function render() {
  const d = S.dados;
  const todas = d.historias;
  const doTema = S.tema ? todas.filter((h) => h.temas.includes(S.tema)) : todas;
  const porPeso = [...doTema].sort((a, b) => b.peso - a.peso);
  const porHora = [...doTema].sort((a, b) => b.quando.localeCompare(a.quando));

  // cabeçalho
  document.body.className = `pais-${PAIS}`;
  document.title = `Imigração · ${NOME[PAIS]} · Radar do Câmbio`;
  $("#nome-pais").textContent = NOME[PAIS];
  $("#data-edicao").textContent = new Date().toLocaleDateString("pt-BR", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  $("#linha-fina").textContent = `${todas.length} histórias reunidas de ${d.manchetes} manchetes nos últimos ${d.dias} dias`;
  $("#atualizado").textContent = d.coleta && d.coleta.quando ? `Atualizado ${d.coleta.quando.slice(-5)}` : "";
  $$(".edicoes a").forEach((a) => {
    const ativo = a.dataset.pais === PAIS;
    a.classList.toggle("ativo", ativo);
    if (ativo) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });

  // editorias (temas), com contagem
  const cont = (t) => todas.filter((h) => h.temas.includes(t)).length;
  $("#editorias").innerHTML = [["", "Capa", todas.length], ...d.temas.map((t) => [t, t, cont(t)]).filter((x) => x[2])]
    .map(([v, rot, n]) => `<button type="button" data-tema="${esc(v)}" class="${S.tema === v ? "ativo" : ""}" aria-pressed="${S.tema === v}">${esc(rot)}<i>${n}</i></button>`).join("");

  // capa: o maior peso em destaque, os dois seguintes abaixo
  const [lead, ...resto] = porPeso;
  if (!lead) {
    $("#capa-principal").innerHTML = `<div class="vazio">Nenhuma notícia nesta editoria no período.</div>`;
  } else {
    const outras = lead.fontes.filter((f) => f.link !== lead.link).slice(0, 4);
    $("#capa-principal").innerHTML = `
      <article class="destaque">${foto(lead, "foto foto--capa")}${chapeu(lead)}
        <h2 class="manchete"><a href="${href(lead.link)}" target="_blank" rel="noopener noreferrer">${esc(lead.titulo)}</a></h2>
        ${lead.resumo && lead.resumo.slice(0, 60) !== lead.titulo.slice(0, 60) ? `<p class="linha-fina-materia">${esc(lead.resumo)}</p>` : ""}
        ${credito(lead, true)}
        ${outras.length ? `<p class="tambem-rot">Também em ${lead.fontes.length - 1} ${lead.fontes.length - 1 === 1 ? "jornal" : "jornais"}</p><ul class="tambem">${outras.map((f) =>
          `<li><span>${esc(f.fonte)}</span><a href="${href(f.link)}" target="_blank" rel="noopener noreferrer">${esc(f.titulo)}</a></li>`).join("")}</ul>` : ""}
      </article>
      ${resto.length ? `<div class="secundarias">${resto.slice(0, 2).map((h) => materia(h)).join("")}</div>` : ""}`;
  }
  const naCapa = new Set(porPeso.slice(0, 3).map((h) => h.link));

  // última hora: as mais recentes, fora as que já estão na capa
  const ultimas = porHora.filter((h) => !naCapa.has(h.link)).slice(0, 9);
  $("#ultima-hora").innerHTML = ultimas.length ? ultimas.map((h) => `<li><time datetime="${h.quando.replace(" ", "T")}">${hora(h.quando)}</time>
    <div><a href="${href(h.link)}" target="_blank" rel="noopener noreferrer">${esc(h.titulo)}</a><small>${esc(h.fonte)} · ${relativo(h.quando)}</small></div>
    ${foto(h, "foto foto--mini")}</li>`).join("")
    : `<li><span></span><small>Nada mais recente.</small></li>`;

  // blocos por editoria (só na capa, sem tema escolhido)
  if (S.tema) $("#blocos").innerHTML = "";
  else {
    const usadas = new Set([...naCapa, ...ultimas.map((h) => h.link)]);
    $("#blocos").innerHTML = d.temas.map((t) => {
      const hs = todas.filter((h) => h.temas.includes(t) && !usadas.has(h.link)).sort((a, b) => b.peso - a.peso).slice(0, 4);
      if (hs.length < 2) return "";
      hs.forEach((h) => usadas.add(h.link));
      return `<section class="bloco" aria-label="${esc(t)}"><div class="bloco-cab">
        <h2 class="titulo-secao">${esc(t)}</h2><button type="button" class="ver-tudo" data-tema="${esc(t)}">Ver ${cont(t)} →</button></div>
        <div class="bloco-grade">${hs.map((h) => materia(h, t)).join("")}</div></section>`;
    }).join("");
  }

  renderArquivo(porHora);
}

function renderArquivo(porHora) {
  const q = S.busca;
  const lista = porHora.filter((h) => !q || semAcento(h.titulo).includes(q) || h.fontes.some((f) => semAcento(f.fonte).includes(q)));
  $("#contagem").textContent = `${lista.length} ${lista.length === 1 ? "história" : "histórias"}${S.tema ? ` em ${S.tema}` : ""}${q ? " com a busca" : ""}`;
  const hoje = chaveDia(new Date()), ontem = chaveDia(new Date(Date.now() - 864e5));
  const grupos = new Map();
  lista.forEach((h) => { const k = h.quando.slice(0, 10); if (!grupos.has(k)) grupos.set(k, []); grupos.get(k).push(h); });
  $("#arquivo-lista").innerHTML = lista.length ? [...grupos].map(([k, hs]) => {
    const dt = new Date(k + "T12:00");
    const nome = k === hoje ? "Hoje" : k === ontem ? "Ontem" : dt.toLocaleDateString("pt-BR", { weekday: "long" });
    return `<div class="dia"><h3>${nome[0].toUpperCase() + nome.slice(1)}<small>${dt.toLocaleDateString("pt-BR", { day: "numeric", month: "long" })} · ${hs.length}</small></h3>
      <ol>${hs.map((h) => `<li><time>${hora(h.quando)}</time><div><a href="${href(h.link)}" target="_blank" rel="noopener noreferrer">${esc(h.titulo)}</a>
        <small>${esc(h.fonte)}${h.fontes.length > 1 ? ` e mais ${h.fontes.length - 1}` : ""}${h.temas.length ? ` · ${esc(h.temas.join(", "))}` : ""}</small></div></li>`).join("")}</ol></div>`;
  }).join("") : `<div class="vazio">Nenhuma notícia encontrada.</div>`;
}

/* ------------------------------------------------------------ eventos */
$("#btn-atualizar").addEventListener("click", atualizar);
document.addEventListener("click", (ev) => {
  const t = ev.target.closest("[data-tema]");
  if (!t) return;
  S.tema = t.dataset.tema;
  render();
  if (t.classList.contains("ver-tudo")) window.scrollTo({ top: 0 });
});
$("#seg-dias").addEventListener("click", (ev) => {
  const b = ev.target.closest("button"); if (!b) return;
  S.dias = +b.dataset.d;
  $$("#seg-dias button").forEach((x) => x.classList.toggle("ativo", x === b));
  carregar();
});
$("#busca").addEventListener("input", (ev) => {
  S.busca = semAcento(ev.target.value.trim());
  const d = S.dados; if (!d) return;
  const base = S.tema ? d.historias.filter((h) => h.temas.includes(S.tema)) : d.historias;
  renderArquivo([...base].sort((a, b) => b.quando.localeCompare(a.quando)));
});

carregar();
setInterval(carregar, 10 * 60 * 1000);
