"use strict";
/* Painel de vistos: nota de facilidade, explicação ponto a ponto, requisitos com fonte e alertas de notícias. */

const S = { dados: null, pais: "", docVisto: localStorage.getItem("docs:visto") || "" };
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const esc = (t) => String(t ?? "").replace(/[&<>"']/g,
  (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const href = (u) => /^https?:\/\//.test(u) ? esc(u) : "#";
const dataBR = (s) => s ? `${s.slice(8, 10)}/${s.slice(5, 7)}/${s.slice(0, 4)}` : "";
const sinal = (p) => (p > 0 ? "+" : p < 0 ? "−" : "") + Math.abs(p);
const CLASSE = { "Fácil": "f-facil", "Moderado": "f-moderado", "Difícil": "f-dificil", "Muito difícil": "f-muito",
                 "Indisponível": "f-off", "Sem nota": "f-off" };
const NOME_PAIS = { ES: "Espanha", PT: "Portugal" };

async function carregar() {
  try {
    const r = await fetch("/api/vistos", { cache: "no-store" });
    const d = await r.json();
    if (!r.ok) throw new Error(d.erro || r.statusText);
    S.dados = d;
    render();
  } catch (e) {
    $("#vistos").innerHTML = `<div class="vazio">Não consegui carregar os vistos: ${esc(e.message)}</div>`;
  }
}

// passo a passo com caixinhas; o que foi marcado fica salvo neste navegador
const feitos = (id) => { try { return JSON.parse(localStorage.getItem(`passos:${id}`) || "[]"); } catch { return []; } };
function passos(v) {
  if (!v.passos || !v.passos.length) return "";
  const marc = new Set(feitos(v.id));
  const total = v.passos.reduce((a, e) => a + e.itens.length, 0);
  const fontes = v.fontes || [];
  let n = 0;
  return `<details class="det det-passos" data-visto="${esc(v.id)}">
    <summary>Passo a passo <i>${total} itens</i><span class="progresso" data-total="${total}">${marc.size} de ${total} feitos</span></summary>
    ${v.passos.map((e) => `<h4 class="etapa">${esc(e.titulo)}</h4><ul class="checklist">${e.itens.map((q) => {
      const k = n++, f = fontes[q.fonte];
      return `<li><label><input type="checkbox" data-k="${k}" ${marc.has(k) ? "checked" : ""}>
        <span>${q.status === "confirmado" ? "" : `<span class="st st-conf">a conferir</span> `}${esc(q.texto)}${f ? ` <a class="ref" href="${href(f.url)}" target="_blank" rel="noopener noreferrer" title="${esc(f.titulo)}">[${q.fonte + 1}]</a>` : ""}</span></label></li>`;
    }).join("")}</ul>`).join("")}
    <button type="button" class="limpar" data-limpar="${esc(v.id)}">Desmarcar tudo</button>
  </details>`;
}

function cartao(v) {
  const temNota = v.nota != null;
  const soma = v.explicacao.reduce((a, l) => a + l.pontos, 0);
  const fontes = v.fontes || [];
  return `<article class="visto ${CLASSE[v.faixa]}" id="${esc(v.id)}">
    <header class="visto-cab">
      <div>
        <span class="chapeu"><span class="bandeira b-${v.pais}" aria-hidden="true"></span> ${NOME_PAIS[v.pais]} · ${esc(v.codigo)}</span>
        <h2 class="manchete">${esc(v.nome)}</h2>
        <p class="para-quem">${esc(v.para_quem)}</p>
      </div>
      <div class="nota-bloco" aria-label="${temNota ? `Nota ${v.nota} de 100, ${v.faixa}` : v.faixa}">
        <b class="nota-num">${temNota ? v.nota : "—"}</b>
        <span class="nota-faixa">${esc(v.faixa)}</span>
      </div>
    </header>
    ${temNota ? `<div class="barra" aria-hidden="true"><i style="width:${v.nota}%"></i></div>` : ""}

    ${v.alertas.length ? `<div class="alerta"><b>Pode ter mudado</b> · notícias recentes sobre esta via:
      <ul>${v.alertas.map((a) => `<li><a href="${href(a.link)}" target="_blank" rel="noopener noreferrer">${esc(a.titulo)}</a>
        <small>${esc(a.fonte)} · ${dataBR(a.quando)}</small></li>`).join("")}</ul></div>` : ""}

    ${temNota ? `<h3 class="sub">Por que ${v.nota}</h3>
      <ol class="conta">
        <li class="conta-base"><span>100</span>ponto de partida</li>
        ${v.explicacao.map((l) => `<li class="${l.pontos < 0 ? "menos" : "mais"}"><span>${sinal(l.pontos)}</span>${esc(l.texto)}</li>`).join("")}
        <li class="conta-total"><span>= ${v.nota}</span>${100 + soma !== v.nota ? "limitado entre 0 e 100" : esc(v.faixa.toLowerCase())}</li>
      </ol>` : `<p class="sem-nota">${esc(v.motivo_sem_nota || "Sem dados suficientes para dar nota.")}</p>`}

    ${passos(v)}
    <details class="det">
      <summary>Requisitos <i>${v.requisitos.length}</i></summary>
      <ul class="reqs">${v.requisitos.map((q) => {
        const f = fontes[q.fonte];
        return `<li><span class="st st-${q.status === "confirmado" ? "ok" : "conf"}">${q.status === "confirmado" ? "confirmado" : "a conferir"}</span>
          ${esc(q.texto)}${f ? ` <a class="ref" href="${href(f.url)}" target="_blank" rel="noopener noreferrer" title="${esc(f.titulo)}">[${q.fonte + 1}]</a>` : ""}</li>`;
      }).join("")}</ul>
      <p class="caminho"><b>Depois:</b> ${esc(v.caminho)}</p>
    </details>
    <details class="det">
      <summary>Fontes <i>${fontes.length}</i></summary>
      <ol class="fontes">${fontes.map((f) => `<li><a href="${href(f.url)}" target="_blank" rel="noopener noreferrer">${esc(f.titulo)}</a>
        <span class="tipo tipo-${f.tipo === "oficial" ? "of" : "out"}">${esc(f.tipo)}</span></li>`).join("")}</ol>
    </details>
  </article>`;
}

/* ------------------------------------------------------------ lista mestra de documentos */
const docsFeitos = () => { try { return new Set(JSON.parse(localStorage.getItem("docs:feitos") || "[]")); } catch { return new Set(); } };
const ORDEM_CAT = ["Identidade", "Antecedentes", "Formalidades", "Saúde", "Dinheiro", "Trabalho e estudo", "Família", "Formulários e taxas"];

function renderDocs() {
  const d = S.dados, docs = d.documentos || [];
  const nomes = Object.fromEntries(d.vistos.map((v) => [v.id, `${NOME_PAIS[v.pais]} · ${v.nome}`]));
  const sel = $("#docs-visto");
  sel.innerHTML = `<option value="">Todos os vistos</option>` + d.vistos.filter((v) => v.disponivel === true)
    .map((v) => `<option value="${esc(v.id)}" ${S.docVisto === v.id ? "selected" : ""}>${esc(nomes[v.id])}${v.nota != null ? ` (nota ${v.nota})` : ""}</option>`).join("");
  const lista = docs.filter((x) => !S.docVisto || x.vistos.includes(S.docVisto));
  // com um visto escolhido, esconde as instruções que são só do outro país ("Espanha: ...", "D1 (Portugal): ...")
  const paisSel = S.docVisto ? d.vistos.find((v) => v.id === S.docVisto)?.pais : null;
  const outro = paisSel === "PT" ? "Espanha" : paisSel === "ES" ? "Portugal" : null;
  const doPais = (c) => { if (!outro) return true; const pref = c.split(":")[0]; return pref.length > 40 || !pref.includes(outro); };
  const feitos = docsFeitos();
  $("#docs-progresso").textContent = `${lista.filter((x) => feitos.has(x.id)).length} de ${lista.length} documentos`;
  const linha = (rot, val) => val && val !== "—" ? `<div><dt>${rot}</dt><dd>${esc(val)}</dd></div>` : "";
  $("#docs-lista").innerHTML = ORDEM_CAT.map((cat) => {
    const ds = lista.filter((x) => x.categoria === cat);
    if (!ds.length) return "";
    return `<h3 class="etapa">${esc(cat)}</h3><ul class="docs-ul">${ds.map((x) => `
      <li class="doc"><input type="checkbox" data-doc="${esc(x.id)}" ${feitos.has(x.id) ? "checked" : ""} aria-label="Já tenho: ${esc(x.nome)}">
        <details>
          <summary><span class="doc-nome">${esc(x.nome)}</span>${x.status !== "confirmado" ? ` <span class="st st-conf">a conferir</span>` : ""}
            <span class="doc-para">${esc(x.para_que)}</span></summary>
          <div class="doc-corpo">
            <dl class="doc-dl">
              ${linha("Onde tirar", x.onde)}${linha("Validade", x.validade)}${linha("Apostila", x.apostila)}${linha("Tradução", x.traducao)}${linha("Custo", x.custo)}
            </dl>
            <h4 class="sub">Como fazer</h4>
            <ol class="doc-passos">${x.como.filter(doPais).map((c) => `<li>${esc(c)}</li>`).join("")}</ol>
            ${x.obs ? `<p class="doc-obs">${esc(x.obs)}</p>` : ""}
            <p class="doc-vistos"><span class="sub">Exigido em</span> ${x.vistos.map((id) => `<a href="#${esc(id)}">${esc(nomes[id] || id)}</a>`).join(" · ")}</p>
            <p class="doc-fontes"><span class="sub">Fontes</span> ${x.fontes.map((f, i) => `<a href="${href(f.url)}" target="_blank" rel="noopener noreferrer">[${i + 1}] ${esc(f.titulo)}</a> <span class="tipo tipo-${f.tipo === "oficial" ? "of" : "out"}">${esc(f.tipo)}</span>`).join("<br>")}</p>
          </div>
        </details></li>`).join("")}</ul>`;
  }).join("");
}

function render() {
  const d = S.dados;
  const lista = d.vistos.filter((v) => !S.pais || v.pais === S.pais);
  $("#data-edicao").textContent = new Date().toLocaleDateString("pt-BR", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  $("#conferido").textContent = `Dados conferidos em ${dataBR(d.conferido_em)}`;
  $("#perfil").textContent = `Facilidade de imigrar · perfil: ${d.perfil.toLowerCase()}`;
  $("#aviso-vistos").textContent = d.aviso;

  // ranking compacto no topo: do mais fácil ao mais difícil
  $("#ranking").innerHTML = `<h2 class="rotulo-secao">Do mais fácil ao mais difícil</h2><ol class="rank">${lista.map((v) => `
    <li class="${CLASSE[v.faixa]}"><a href="#${esc(v.id)}">
      <span class="rank-nome"><span class="bandeira b-${v.pais}" aria-hidden="true"></span>${esc(v.nome)}</span>
      <span class="rank-barra" aria-hidden="true"><i style="width:${v.nota ?? 0}%"></i></span>
      <b>${v.nota ?? "—"}</b><span class="rank-faixa">${esc(v.faixa)}</span></a></li>`).join("")}</ol>`;

  $("#vistos").innerHTML = lista.map(cartao).join("");
  renderDocs();

  const r = d.regras;
  $("#regras").innerHTML = r.linhas.map((l) => `<li class="${l.pontos < 0 ? "menos" : "mais"}"><span>${sinal(l.pontos)}</span>${esc(l.texto)}</li>`).join("");
  $("#faixas").innerHTML = r.faixas.map((f, i) => `<li class="${Object.values(CLASSE)[i]}"><span>${f.min}+</span>${esc(f.nome)}</li>`).join("") +
    `<li class="f-off"><span>—</span>Indisponível ou sem dados confiáveis</li>`;
  $("#salarios").innerHTML = Object.values(d.paises).map((p) =>
    `<li><span>${esc(p.nome)}</span><a href="${href(p.salario_minimo_fonte.url)}" target="_blank" rel="noopener noreferrer">${esc(p.salario_minimo_txt)}</a></li>`).join("");
}

document.addEventListener("change", (ev) => {
  if (ev.target.id === "docs-visto") {
    S.docVisto = ev.target.value; localStorage.setItem("docs:visto", S.docVisto); renderDocs(); return;
  }
  const dc = ev.target.closest("[data-doc]");
  if (dc) {
    const f = docsFeitos(); dc.checked ? f.add(dc.dataset.doc) : f.delete(dc.dataset.doc);
    localStorage.setItem("docs:feitos", JSON.stringify([...f])); renderDocs(); return;
  }
  const cb = ev.target.closest(".checklist input[type=checkbox]"); if (!cb) return;
  const det = cb.closest(".det-passos"), id = det.dataset.visto;
  const marc = new Set(feitos(id)), k = +cb.dataset.k;
  cb.checked ? marc.add(k) : marc.delete(k);
  localStorage.setItem(`passos:${id}`, JSON.stringify([...marc]));
  const pg = det.querySelector(".progresso"); pg.textContent = `${marc.size} de ${pg.dataset.total} feitos`;
});
document.addEventListener("click", (ev) => {
  const b = ev.target.closest("[data-limpar]"); if (!b) return;
  localStorage.removeItem(`passos:${b.dataset.limpar}`);
  const det = b.closest(".det-passos");
  det.querySelectorAll("input[type=checkbox]").forEach((c) => { c.checked = false; });
  const pg = det.querySelector(".progresso"); pg.textContent = `0 de ${pg.dataset.total} feitos`;
});

$("#filtro-pais").addEventListener("click", (ev) => {
  const b = ev.target.closest("button"); if (!b) return;
  S.pais = b.dataset.p;
  $$("#filtro-pais button").forEach((x) => { x.classList.toggle("ativo", x === b); x.setAttribute("aria-pressed", x === b); });
  render();
});

carregar();
