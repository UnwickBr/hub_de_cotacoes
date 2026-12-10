# Radar do Câmbio: euro, dólar e real

Acompanha euro e dólar em reais (comercial e turismo) e o euro em dólares, guarda o
histórico, lê notícias e dá uma **nota de 0 a 100** para cada moeda dizendo se é uma boa
hora de comprar euro ou dólar.

## As três moedas

- **Euro em reais** (EUR/BRL) e **dólar em reais** (USD/BRL): cada um tem nota, análise,
  alertas e histórico de sinais próprios. No painel, o seletor Euro/Dólar troca a página inteira.
- **Euro em dólares** (EUR/USD): liga as três. Euro em reais = dólar em reais × euro em dólares.
  Se a cotação direta do euro ficar parada por mais de 45 min (já aconteceu na API), o bot usa
  o valor calculado por essa conta na nota e avisa no painel e no terminal.
- **Notícias**: cada manchete recebe dois pesos. Selic, risco fiscal e fluxo mexem nas duas
  moedas; BCE e economia europeia só no euro; Fed e aversão a risco pesam mais no dólar.

## Como usar

**Dê dois cliques em `Bot do Euro.bat`.** Ele abre o painel no navegador e, enquanto a janela
preta estiver aberta, coleta cotação e notícias a cada 30 min e avisa quando a recomendação muda.
Fechou o navegador? Basta abrir http://localhost:8050 de novo.

Comandos avulsos, se preferir o terminal:

| Comando | O que faz |
|---|---|
| `python bot.py coletar` | Baixa cotação, 1 ano de histórico e notícias (rode primeiro) |
| `python bot.py status` | Mostra cotação, recomendação e notícias que mexem no euro |
| `python servidor.py` | Abre o painel web em http://localhost:8050 (é o que o `.bat` faz) |
| `python bot.py monitorar` | Só o monitoramento, sem painel |
| `python bot.py validar` | Testa a nota no histórico do último ano |

Tudo fica salvo em `dados/cotacao.db` (SQLite): cotações dos 5 pares, notícias e sinais emitidos.

## Painel

Recomendação com medidor da nota, números principais (comercial, turismo, variações, posição nos
90 dias, faixa provável em 7 dias, índice das notícias), gráfico de cotação com faixas de
barato/caro e a nota de cada dia, composição da nota, distribuição de preços, RSI, termômetro
das notícias, médias mensais, lista de notícias com filtro e busca, teste da nota no passado e
histórico de sinais. Os dados se atualizam sozinhos a cada 5 minutos.

**Ao vivo:** gráfico minuto a minuto, com 4 casas decimais. Período: 1h, 3h, 6h, 12h, 24h ou 3d.
Agrupamento: 1, 5, 15, 30 ou 60 min. Enquanto o servidor roda, ele grava uma cotação por minuto
na tabela `intraday`, que guarda 30 dias. A cada 10 min também busca as últimas 100 cotações de
cada par, para cobrir buracos (a API não guarda mais que isso). O gráfico se atualiza sozinho a
cada minuto.

**Fonte reserva:** a cada 5 min o servidor também baixa o Yahoo Finance minuto a minuto para o
euro, o dólar e o euro em dólares. Ele aparece como linha tracejada no gráfico ao vivo. O Yahoo
mostra o preço médio, cerca de R$ 0,001 abaixo do preço de venda. Se a cotação direta ficar mais
de 45 min atrás das outras, o preço do topo e a nota usam, nesta ordem:
1. o euro calculado (dólar × euro em dólares), se estiver em dia;
2. senão, o Yahoo mais meio spread, para ficar na base de venda.

O painel avisa qual fonte está em uso.

Arquivos: `servidor.py` (API Flask) e `web/` (HTML, CSS e JS com Plotly servido localmente).

## Como a nota é calculada

- **55%: o euro está barato?** Posição do preço nos últimos 90 dias e distância da média de 30 dias.
- **45%: o euro deve subir logo?** Se sim, comprar agora compensa.
  - tendência da última semana
  - RSI (subiu ou caiu rápido demais e tende a corrigir)
  - **notícias**: cada manchete recebe pontos pelo efeito provável (Selic, BCE, risco fiscal,
    fluxo de capital, Fed, commodities, crise política etc.). Notícias recentes pesam mais e a
    mesma história repetida em vários sites pesa menos. As regras ficam em `noticias.py` (`REGRAS`).

| Nota | Recomendação |
|---|---|
| ≥ 70 | COMPRAR AGORA |
| 55–69 | BOM MOMENTO: compre uma parte |
| 42–54 | NEUTRO: parcele ou compre só o necessário |
| < 42 | ESPERAR |

## Alertas

- **Windows**: notificação na bandeja do sistema quando a recomendação muda.
- **Telegram** (opcional): crie um bot com o @BotFather e defina as variáveis
  `TELEGRAM_TOKEN` e `TELEGRAM_CHAT_ID`.
- **Preço-alvo** (opcional): `set PRECO_ALVO_EURO=6.00` e/ou `set PRECO_ALVO_DOLAR=5.40` avisam quando o comercial ficar abaixo disso.

## Limites

Câmbio é muito difícil de prever. No teste do último ano, a nota acertou a direção um pouco mais
do que o acaso, principalmente no sinal "COMPRAR AGORA". Use para decidir **quando parcelar**,
não como garantia. Não é recomendação financeira.

## Jornal de imigração (Espanha e Portugal)

Há uma página por país, no formato de jornal:
- `http://localhost:8050/imigracao/espanha`
- `http://localhost:8050/imigracao/portugal`

Os links ficam no menu ("Imigração") e no rodapé do painel. As manchetes sobre imigração e
imigrantes vêm do Google Notícias nas edições da Espanha, de Portugal e do Brasil; as notícias
sobre outros países ficam de fora.

As matérias de vários jornais sobre o mesmo fato viram uma só "história", com a lista "Também em".

**Como a página se organiza:**
- **Capa:** a história de maior peso em destaque e as duas seguintes abaixo dela.
- **Última hora:** as histórias mais recentes.
- **Editorias por tema:**
  - leis e documentos;
  - política;
  - trabalho;
  - integração e serviços;
  - brasileiros;
  - crimes e vítimas;
  - fronteiras e chegadas.
- **Todas as notícias:** arquivo por dia, com busca e período de 7, 30 ou 90 dias.

**O peso:** soma 2 pontos por jornal que publicou o fato, mais o peso do tema, mais até 4 pontos
pela novidade (esses pontos caem pela metade a cada 24 h). A manchete de cada história vem de um
jornal, nunca de rede social. Tudo sai de regras fixas em `imigracao.py`; nada é escrito nem
escolhido por IA.

A coleta roda junto com a do câmbio, a cada 30 min, na tabela `noticias_imigracao`. Essas
notícias não entram na nota do euro nem na do dólar. Para coletar à mão: `python imigracao.py`.

## Vistos: facilidade de imigrar

Página `http://localhost:8050/imigracao/vistos` (aba "Vistos" no jornal de imigração). Perfil:
brasileiro sem outra cidadania europeia.

- **Dados:** `vistos.json` guarda requisitos, valores, passo a passo e fontes de cada visto, com a
  data em que foram conferidos. Cada item está marcado como "confirmado" ou "a conferir". As
  listas de documentos de Portugal vêm das checklists oficiais do VFS Global; as da Espanha, das
  páginas do Consulado da Espanha em São Paulo.
- **Nota de 0 a 100:** sai de regras fixas em `vistos.py`. O visto começa com 100 e ganha ou perde
  pontos pelos mesmos critérios (renda exigida em múltiplos do salário mínimo, oferta de emprego,
  fila da AIMA, idioma, prazo para a nacionalidade…). A página mostra a conta de cada visto e a
  tabela completa de regras.
- **Alertas:** notícias recentes do jornal que citam aquele visto aparecem no cartão ("pode ter
  mudado").
- **Passo a passo:** as caixinhas marcadas ficam salvas no navegador.
- **Lista de documentos:** são 22 documentos (passaporte, antecedentes, apostila, tradução, seguro
  ou PB4, atestado médico, comprovantes de renda, contrato, diploma, certidões, termo CPLP, taxas…).
  Cada um traz onde tirar no Brasil, como fazer, validade, apostila, tradução, custo, em quais
  vistos é exigido e as fontes. Dá para filtrar por visto e marcar o que já tem.

Não é aconselhamento jurídico: confirme no consulado antes de decidir.

## Publicar na Vercel

Na nuvem não há um processo sempre ligado nem disco permanente. Por isso, ali o bot funciona
assim:

- **Banco:** Postgres (por exemplo, Neon), indicado pela variável `DATABASE_URL`. No PC, sem essa
  variável, continua o SQLite de sempre.
- **Coleta sob demanda:** ao abrir o painel, o bot coleta se os dados tiverem mais de 30 min (câmbio
  e imigração). No gráfico ao vivo, a cotação atual é buscada a cada minuto e o Yahoo a cada 5 min.
- **Cron diário:** `vercel.json` chama `/api/cron` uma vez por dia, que é o limite do plano grátis.
- **Senha:** o painel pede a senha definida em `PAINEL_SENHA`.

Passo a passo:

1. No projeto da Vercel, em **Storage** (ou Marketplace), crie um banco **Neon Postgres** e conecte
   ao projeto. Isso cria a variável `DATABASE_URL`.
2. Em **Settings → Environment Variables**, crie:
   - `PAINEL_SENHA`: a senha do painel;
   - `CRON_SECRET`: um texto longo e aleatório, para o cron;
   - `FLASK_SECRET` (opcional): outro texto aleatório.
3. Faça um novo deploy (Redeploy).
4. Opcional: para levar o histórico do PC para a nuvem, no PC:

   ```
   set DATABASE_URL=<a URL do Neon>
   python migrar_para_postgres.py
   ```

Limites: no plano grátis da Vercel, a coleta automática só roda uma vez por dia. Fora isso, os
dados se atualizam quando você abre o painel, e essa abertura pode levar de 10 a 20 s se os dados
estiverem velhos. As notificações do Windows não existem na nuvem; o Telegram funciona se
`TELEGRAM_TOKEN` e `TELEGRAM_CHAT_ID` estiverem definidos.
