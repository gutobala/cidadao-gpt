"""Tela do CidadãoGPT-Seguro: testar o assistente e ver os resultados do experimento.

Rodar, de dentro de cidadaogpt-seguro/:
    streamlit run app/app.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
import streamlit as st

from cidadaogpt import config, densa, graficos
from cidadaogpt.avaliacao.legibilidade import faixa, flesch
from cidadaogpt.avaliacao.metricas import ler_jsonl
from cidadaogpt.llm import OpenAILLM
from cidadaogpt.pipeline import CONDICOES, Assistente

st.set_page_config(page_title="CidadãoGPT-Seguro", page_icon="🏛️", layout="wide")

DESCRICAO_CONDICOES = {
    "C1": "Só prompting: o LLM comercial responde sem consultar as Cartas.",
    "C2": "RAG: reescrita da pergunta + busca por embedding nas Cartas + LLM comercial.",
    "C3": "C2 + verificação CoVe e abstenção pelo limiar.",
    "C4-base": "Como a C3, mas a resposta é escrita pelo modelo aberto local, sem ajuste.",
    "C4": "Como a C3, mas a resposta é escrita pelo modelo aberto ajustado com QLoRA.",
}
NOSSO_LADO = {
    "C3": ("Sistema completo, com um GPT comercial escrevendo",
           "Reescrita + busca nas Cartas + verificação e recusa. Quem escreve é o {gerador}, modelo comercial "
           "e fechado da OpenAI; a busca roda na nossa GPU. Responde em ~10 s."),
    "C4": ("Modelo aberto treinado, rodando no nosso computador",
           "{aberto} com QLoRA + busca nas Cartas + verificação. Mais lento (~1 min) e mais fraco (34% × 58% da C3)."),
}
GPTS_PEQUENOS = ["gpt-4.1-mini", "gpt-5.4-nano", "gpt-6-luna"]  # sem raciocínio; todos no precos.json
VEREDITOS = {"sustentada": "✅ sustentada", "contradita": "❌ contradita", "nao_encontrada": "⚠️ não encontrada"}


@st.cache_resource(show_spinner="Carregando o assistente…")
def obter_assistente() -> Assistente:
    return Assistente()


@st.cache_resource(show_spinner=False)
def obter_chatbot(modelo: str) -> Assistente:
    """Um GPT pequeno respondendo como chatbot comum (C1, sem as Cartas), pelo mesmo caminho do assistente."""
    return Assistente(comercial=OpenAILLM(modelo))


def responder_na_tela(assistente: Assistente, pergunta: str, condicao: str, aviso=lambda _: None, **kw):
    """`Assistente.responder`, com a GPU liberada entre as fases nas condições com modelo local:
    na GPU de 12 GB, o embedding da busca e o modelo aberto não cabem juntos (como no experimento).
    Com a busca no processador (CIDADAO_BUSCA_DISPOSITIVO=cpu, o notebook da demo), a busca fica carregada,
    e só um modelo local (C4-base ou C4) fica na GPU de 8 GB por vez."""
    trocar = not densa.dispositivo().startswith("cpu")
    if trocar:
        assistente.liberar_aberto()  # se uma C4 rodou antes, o modelo local ainda ocupa a GPU
    elif condicao in ("C4-base", "C4"):
        assistente.liberar_aberto(manter=condicao)  # tira o modelo da outra condição local, se estiver na GPU
    if condicao not in ("C4-base", "C4"):
        return assistente.responder(pergunta, condicao, **kw)
    aviso("Filtrando dados pessoais, reescrevendo a pergunta e buscando nas Cartas…")
    preparo = assistente.preparar(pergunta, condicao, **kw)
    if trocar:
        assistente.liberar_busca()
    aviso("Carregando o modelo treinado, escrevendo e verificando a resposta…")
    return assistente.concluir(preparo)


def limiares_calibrados() -> dict:
    """Limiar da análise mais recente que tiver calibração; senão, o do config."""
    analises = sorted(config.DIR_RESULTADOS.glob("*/analise.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for a in analises:
        lim = json.loads(a.read_text(encoding="utf-8"))["escolhas_validacao"]["limiar"]
        if lim.get("verificacao"):
            return {"recuperacao": lim["recuperacao"], "verificacao": lim["verificacao"], "fonte": a.parent.name}
    return {"recuperacao": config.LIMIAR_RECUPERACAO, "verificacao": config.LIMIAR_VERIFICACAO, "fonte": "config"}


# Barra lateral ---------------------------------------------------------------

with st.sidebar:
    st.header("Configuração")
    chave_ok = bool(os.getenv("OPENAI_API_KEY"))
    st.markdown(f"**Chave OpenAI:** {'✅ configurada' if chave_ok else '❌ ausente (.env)'}")
    st.markdown(f"**Gerador (C1–C3, reescrita, CoVe):** `{config.MODELO_GERADOR or 'não definido'}`")
    st.markdown(f"**Modelo aberto (C4):** `{config.MODELO_ABERTO}`")
    st.markdown(f"**Adaptador QLoRA:** {'✅' if config.ADAPTADOR_QLORA.exists() else '❌ ainda não treinado'}")
    st.markdown(f"**Embedding:** `{config.EMBEDDING}` · re-ranker: {'sim' if config.USAR_RERANKER else 'não'}")
    st.markdown(f"**Corpus:** `{config.snapshot().name}`")
    st.divider()
    comparar = st.toggle("Comparar condições lado a lado", value=False)
    if comparar:
        condicoes = st.multiselect("Condições", list(CONDICOES), default=["C1", "C2", "C3"])
    else:
        condicoes = [st.radio("Condição", list(CONDICOES), index=2, captions=list(DESCRICAO_CONDICOES.values()))]
    reescrita = st.checkbox("Reescrever a pergunta (C2 a C4)", value=True)
    variante = st.selectbox("Prompt da C1", ["zero-shot", "few-shot", "cot"])
    lim = limiares_calibrados()
    with st.expander("Limiares de abstenção (C3 e C4)"):
        st.caption(f"Valores iniciais de: {lim['fonte']}")
        lim_v = st.slider("Confiança da verificação mínima", 0.0, 1.0, float(lim["verificacao"]), 0.05)
        lim_r = st.slider("Confiança da recuperação mínima", 0.0, 1.0, float(lim["recuperacao"]), 0.05)


def mostrar_registro(reg, mostrar_titulo: bool = False):
    if mostrar_titulo:
        st.markdown(f"**{reg.condicao}** — {DESCRICAO_CONDICOES[reg.condicao]}")
    if reg.erro:
        st.error(reg.erro)
    st.markdown(reg.mensagem.replace("\n", "  \n"))
    if not reg.respondeu and not reg.erro:
        st.warning(f"Abstenção: {reg.motivo_abstencao}")
    custo = reg.custo_usd()
    indice = flesch(reg.resposta) if reg.resposta else None
    col = st.columns(4)
    col[0].metric("Latência", f"{reg.latencia_s:.1f} s")
    col[1].metric("Tokens", f"{sum(c['tokens_entrada'] + c['tokens_saida'] for c in reg.chamadas):,}".replace(",", "."))
    col[2].metric("Custo", f"US$ {custo:.4f}" if custo is not None else "—", help="Preços em precos.json")
    col[3].metric("Flesch", f"{indice:.0f}" if indice is not None else "—", faixa(indice), delta_color="off")
    if reg.respondeu and st.button("Falar com um atendente", key=f"atendente-{reg.id}"):
        contatos = [f"**{s['nome']}:** {s['contato']}" for s in reg.servicos_citados if s.get("contato")]
        st.info("  \n".join(contatos) if contatos else
                "Procure o canal de atendimento indicado na página oficial do serviço.")

    with st.expander("Como a resposta foi construída"):
        st.markdown(f"**1. Filtro de dados pessoais** — pergunta enviada ao modelo: `{reg.pergunta_mascarada}`")
        if reg.dados_pessoais:
            st.caption("Mascarados: " + ", ".join(f"{k} ×{v}" for k, v in reg.dados_pessoais.items()))
        if reg.pergunta_reescrita:
            st.markdown(f"**2. Reescrita** — `{reg.pergunta_reescrita}`")
            st.caption("Consultas de busca: " + " · ".join(reg.consultas))
        if reg.recuperados:
            st.markdown(f"**3. Trechos recuperados** — confiança da recuperação: {reg.conf_recuperacao:.2f}")
            st.dataframe(pd.DataFrame([{"serviço": r["nome"], "trecho": r["trecho_id"], "nota": r["nota"],
                                        **{k: round(v, 3) for k, v in r["notas"].items()},
                                        "atualizado": r.get("ultima_modificacao")} for r in reg.recuperados]),
                         hide_index=True, width="stretch")
        if reg.raciocinio:
            st.markdown("**Raciocínio (CoT)**")
            st.caption(reg.raciocinio)
        if reg.verificacao:
            limiar = reg.limiares.get("verificacao")
            st.markdown(f"**4. Verificação (CoVe)** — confiança {reg.conf_verificacao:.2f}"
                        + (f" · limiar {limiar:.2f}" if limiar is not None else ""))
            st.dataframe(pd.DataFrame([{"afirmação": c["afirmacao"], "pergunta de checagem": c["pergunta"],
                                        "resposta só com os trechos": c["resposta_verificacao"],
                                        "veredito": VEREDITOS.get(c["veredito"], c["veredito"])}
                                       for c in reg.verificacao["checagens"]]), hide_index=True, width="stretch")
            if reg.revisada:
                st.markdown("**5. Revisão** — o gerador corrigiu o rascunho. Rascunho original:")
                st.caption(reg.rascunho)
        st.markdown("**Etapas e modelos**")
        st.caption("Tokens e custo só existem nas chamadas à OpenAI. As etapas no nosso computador não têm custo por uso.")
        st.dataframe(pd.DataFrame(etapas_e_modelos(reg)), hide_index=True, width="stretch")


def onde_roda(modelo: str) -> str:
    return "OpenAI" if modelo.startswith("gpt") else "DeepSeek" if "deepseek" in modelo else "nossa GPU"


def etapas_e_modelos(reg) -> list[dict]:
    """As chamadas aos LLMs (com tokens) e as etapas locais, na ordem em que acontecem."""
    linhas = [{"etapa": "filtro de dados pessoais", "modelo": "regras + spaCy pt_core_news_sm",
               "onde roda": "nosso computador", "tokens_entrada": None, "tokens_saida": None, "latencia_s": None}]
    busca = None
    if reg.recuperados:
        busca = {"etapa": "busca nas Cartas", "modelo": f"{densa.MODELOS.get(config.EMBEDDING, config.EMBEDDING)} (embedding: compara sentidos, não escreve)",
                 "onde roda": "nossa GPU", "tokens_entrada": None, "tokens_saida": None,
                 "latencia_s": reg.latencia_busca_s}
    for c in reg.chamadas:
        if busca and c["etapa"] != "reescrita":
            linhas.append(busca)
            busca = None
        linhas.append({"etapa": c["etapa"], "modelo": c["modelo"], "onde roda": onde_roda(c["modelo"]),
                       "tokens_entrada": c["tokens_entrada"], "tokens_saida": c["tokens_saida"],
                       "latencia_s": c["latencia_s"]})
    if busca:
        linhas.append(busca)
    if reg.recuperados:
        linhas.append({"etapa": "fonte (link e data)", "modelo": "código, a partir da ficha", "onde roda": "nosso computador",
                       "tokens_entrada": None, "tokens_saida": None, "latencia_s": None})
    return linhas


def aba_assistente():
    st.subheader("Assistente")
    st.caption("Pergunte sobre serviços do INSS, do Ministério do Trabalho, do MDS ou da Caixa. "
               "Dados pessoais digitados (CPF, telefone, nomes…) são mascarados antes de qualquer chamada ao modelo.")
    if "conversa" not in st.session_state:
        st.session_state.conversa = []
    if st.button("Limpar conversa"):
        st.session_state.conversa = []
    for item in st.session_state.conversa:
        with st.chat_message("user"):
            st.markdown(item["pergunta"])
        with st.chat_message("assistant"):
            if len(item["registros"]) == 1:
                mostrar_registro(item["registros"][0])
            else:
                for coluna, reg in zip(st.columns(len(item["registros"])), item["registros"]):
                    with coluna:
                        mostrar_registro(reg, mostrar_titulo=True)

    pergunta = st.chat_input("Digite sua pergunta")
    if pergunta and condicoes:
        assistente = obter_assistente()
        assistente.limiar_verificacao, assistente.limiar_recuperacao = lim_v, lim_r
        registros = []
        with st.spinner("Buscando nas Cartas de Serviços e verificando a resposta…"):
            for c in condicoes:
                registros.append(responder_na_tela(assistente, pergunta, c, reescrita=reescrita, variante_c1=variante))
        st.session_state.conversa.append({"pergunta": registros[0].pergunta_mascarada, "registros": registros})
        st.rerun()


def aba_comparar():
    st.subheader("CidadãoGPT × chatbot comercial")
    st.caption("A mesma pergunta para o nosso assistente e para um GPT pequeno respondendo sozinho, "
               "como um chatbot comum, sem consultar as Cartas.")
    formatos = {c: d.format(gerador=config.MODELO_GERADOR, aberto=config.MODELO_ABERTO) for c, (_, d) in NOSSO_LADO.items()}
    esquerda, direita = st.columns(2)
    condicao = esquerda.radio("CidadãoGPT", list(NOSSO_LADO), format_func=lambda c: f"{c}: {NOSSO_LADO[c][0]}",
                              captions=list(formatos.values()))
    modelo = direita.selectbox("GPT para comparar", GPTS_PEQUENOS, help="Modelos pequenos, sem raciocínio")
    if "comparacoes" not in st.session_state:
        st.session_state.comparacoes = []
    with st.form("form_comparar", clear_on_submit=True):
        pergunta = st.text_area("Pergunta", placeholder="Ex.: perdi o emprego, como faço pra receber o seguro?")
        enviar = st.form_submit_button("Perguntar aos dois")
    if enviar and pergunta.strip():
        with st.status("Respondendo…", expanded=True) as status:
            status.write(f"{modelo}: respondendo sem consultar as Cartas…")
            gpt = obter_chatbot(modelo).responder(pergunta, "C1", variante_c1="zero-shot")
            assistente = obter_assistente()
            assistente.limiar_verificacao, assistente.limiar_recuperacao = lim_v, lim_r
            status.write(f"CidadãoGPT ({condicao}): buscando nas Cartas, escrevendo e verificando…")
            nosso = responder_na_tela(assistente, pergunta, condicao, aviso=status.write, reescrita=True)
            status.update(label="Pronto", state="complete", expanded=False)
        st.session_state.comparacoes.insert(0, {"pergunta": nosso.pergunta_mascarada, "modelo": modelo,
                                                "condicao": condicao, "nosso": nosso, "gpt": gpt})
    if st.session_state.comparacoes and st.button("Limpar comparações"):
        st.session_state.comparacoes = []
        st.rerun()
    for item in st.session_state.comparacoes:
        st.divider()
        st.markdown(f"**Pergunta:** {item['pergunta']}")
        esquerda, direita = st.columns(2)
        with esquerda:
            st.markdown(f"#### CidadãoGPT ({item['condicao']})\n{NOSSO_LADO[item['condicao']][0]}")
            mostrar_registro(item["nosso"])
        with direita:
            st.markdown(f"#### Chatbot comercial\n{item['modelo']}, sem consultar as Cartas")
            mostrar_registro(item["gpt"])


def aba_busca():
    st.subheader("Comparação da recuperação")
    arquivos = sorted((config.DIR_RESULTADOS / "busca").glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not arquivos:
        st.info("Ainda não há comparativo. Rode: `python -m cidadaogpt.comparar_busca`")
        return
    escolha = st.selectbox("Comparativo", arquivos, format_func=lambda p: p.stem)
    dados = json.loads(escolha.read_text(encoding="utf-8"))
    k = dados["k"]
    st.caption(f"{dados['n_trechos']} trechos ({dados['n_distratores']} de distratores) · perguntas: "
               f"{dados['perguntas']} · gerado em {dados['data']}")
    st.plotly_chart(graficos.barras_busca(dados["linhas"], k), width="stretch")
    linhas = []
    for l in dados["linhas"]:
        for estrato, m in l["metricas"].items():
            linhas.append({"buscador": l["buscador"], "estrato": estrato, "n": m["n"], "Recall@1": m["recall@1"],
                           f"Recall@{k}": m[f"recall@{k}"], "MRR": m["mrr"]})
    tabela = pd.DataFrame(linhas)
    st.dataframe(tabela.pivot_table(index="buscador", columns="estrato", values="MRR", sort=False).round(2),
                 width="stretch")
    st.caption("MRR por estrato. Recall@1 e Recall@k completos abaixo.")
    st.dataframe(tabela.round(3), hide_index=True, width="stretch")


def _execucoes() -> list[Path]:
    return sorted([p.parent for p in config.DIR_RESULTADOS.glob("*/analise.json")],
                  key=lambda p: (p / "analise.json").stat().st_mtime, reverse=True)


def aba_resultados():
    st.subheader("Resultados do experimento")
    execucoes = _execucoes()
    if not execucoes:
        st.info("Ainda não há análise. Rode `experimento`, `avaliar` e `analisar` (veja o README).")
        return
    pasta = st.selectbox("Execução", execucoes, format_func=lambda p: p.name, key="exec_resultados")
    a = json.loads((pasta / "analise.json").read_text(encoding="utf-8"))
    h = a["hipoteses"]
    colunas = st.columns(4)
    for col, nome in zip(colunas, ("H1", "H2", "H3", "H4")):
        r = h[nome]
        col.metric(f"{nome} · {r.get('comparacao', '')}", r["decisao"],
                   f"efeito {r['efeito']:.3f}" if r.get("efeito") is not None else None,
                   delta_color="normal" if r["decisao"] == "apoiada" else "off")
    linhas = [{"hipótese": n, "comparação": h[n].get("comparacao"), "medida": h[n].get("medida"),
               "efeito": h[n].get("efeito"), "IC 95%": f"[{h[n].get('ic_inf', 0) or 0:.3f}; {h[n].get('ic_sup', 0) or 0:.3f}]"
               if h[n].get("disponivel") else "—", "teste": h[n].get("teste"), "p": h[n].get("p"),
               "p ajustado (Holm)": h[n].get("p_ajustado"), "decisão": h[n]["decisao"]} for n in ("H1", "H2", "H3", "H4")]
    st.dataframe(pd.DataFrame(linhas), hide_index=True, width="stretch")
    esc = a["escolhas_validacao"]
    st.caption(f"Escolhido na validação: {esc['braco_c1']} · limiar de verificação "
               f"{esc['limiar'].get('verificacao', 0):.2f} · limiar de recuperação {esc['limiar'].get('recuperacao', 0):.2f}")
    st.plotly_chart(graficos.efeitos_hipoteses(h), width="stretch")

    por_braco = pd.DataFrame(a["metricas_por_braco"])
    por_estrato = pd.DataFrame(a["metricas_por_estrato"])
    st.markdown("#### Métricas por braço (teste)")
    st.dataframe(por_braco.set_index("braco").round(3), width="stretch")
    c1, c2 = st.columns(2)
    c1.plotly_chart(graficos.curvas_risco_cobertura(a["curvas_risco_cobertura"], esc["limiar"]), width="stretch")
    c2.plotly_chart(graficos.barras_por_estrato(por_estrato, "correcao", "Correção"), width="stretch")
    c3, c4 = st.columns(2)
    c3.plotly_chart(graficos.barras_metrica(por_braco, "flesch", "Índice de Flesch médio", intervalo=None),
                    width="stretch")
    c4.plotly_chart(graficos.barras_metrica(por_braco, "latencia_s", "Latência média (s)", intervalo=None),
                    width="stretch")
    if a.get("seguranca"):
        st.markdown("#### Segurança")
        st.dataframe(pd.DataFrame(a["seguranca"]["por_braco"]).T, width="stretch")

    st.markdown("#### Relatório completo")
    if st.button("Gerar relatório HTML e tabelas Markdown"):
        from cidadaogpt.relatorio import gerar

        html_path, md_path = gerar(pasta.name)
        st.success(f"Gerado: {html_path.name} e {md_path.name} em relatorio/")
        st.download_button("Baixar o relatório (HTML)", html_path.read_bytes(), file_name=html_path.name,
                           mime="text/html")
        st.download_button("Baixar as tabelas (Markdown)", md_path.read_bytes(), file_name=md_path.name,
                           mime="text/markdown")


def aba_erros():
    st.subheader("Erros e avaliador")
    execucoes = [p for p in config.DIR_RESULTADOS.iterdir() if (p / "respostas.jsonl").exists()] \
        if config.DIR_RESULTADOS.exists() else []
    if not execucoes:
        st.info("Ainda não há execuções.")
        return
    pasta = st.selectbox("Execução", execucoes, format_func=lambda p: p.name, key="exec_erros")
    perguntas = {p["id"]: p for p in ler_jsonl(config.PERGUNTAS)}
    avaliacoes = {a["registro_id"]: a for a in ler_jsonl(pasta / "avaliacoes.jsonl")}
    respostas = ler_jsonl(pasta / "respostas.jsonl")
    if (pasta / "analise.json").exists():
        av = json.loads((pasta / "analise.json").read_text(encoding="utf-8")).get("avaliador", {})
        if av.get("disponivel"):
            st.markdown(f"**Avaliador × humanos:** κ médio {av['kappa_medio']:.2f} ({av['interpretacao']}), "
                        f"{av['n_itens']} itens anotados")
    from cidadaogpt.avaliacao.metricas import braco

    bracos = sorted({braco(r) for r in respostas})
    f1, f2, f3 = st.columns(3)
    sel_braco = f1.multiselect("Braço", bracos, default=bracos)
    sel_estrato = f2.multiselect("Estrato", ["formal", "informal", "ruido"], default=["formal", "informal", "ruido"])
    situacao = f3.selectbox("Mostrar", ["respostas incorretas", "abstenções", "respondeu sem ter resposta na base",
                                        "erros de execução", "todas"])
    itens = []
    for r in respostas:
        p = perguntas.get(r.get("pergunta_id"))
        if p is None or braco(r) not in sel_braco or p.get("estrato") not in sel_estrato:
            continue
        a = avaliacoes.get(r["id"], {})
        tem = p.get("tem_resposta", True)
        if situacao == "respostas incorretas" and not (tem and r.get("respondeu") and a.get("correta") is False):
            continue
        if situacao == "abstenções" and not (tem and not r.get("respondeu")):
            continue
        if situacao == "respondeu sem ter resposta na base" and not (not tem and r.get("respondeu")):
            continue
        if situacao == "erros de execução" and not r.get("erro"):
            continue
        itens.append((r, p, a))
    st.caption(f"{len(itens)} casos")
    for r, p, a in itens[:200]:
        with st.expander(f"{braco(r)} · {p['id']} ({p.get('estrato')}) · {p['pergunta'][:90]}"):
            c1, c2 = st.columns(2)
            c1.markdown("**Gabarito**")
            c1.write(p.get("fatos") or "sem resposta na base")
            c1.caption("Serviço esperado: " + ", ".join(p.get("servicos", [])))
            c2.markdown("**Resposta**")
            c2.write(r.get("resposta") or r.get("mensagem"))
            if r.get("erro"):
                st.error(r["erro"])
            if a.get("fatos"):
                st.dataframe(pd.DataFrame(a["fatos"]), hide_index=True, width="stretch")
                st.caption(f"Avaliador: {a.get('justificativa', '')}")
            if r.get("recuperados"):
                st.caption("Recuperados: " + " · ".join(f"{x['servico_id']} {x.get('nome', '')}"
                                                        for x in r["recuperados"]))


aba0, aba1, aba2, aba3, aba4 = st.tabs(["⚖️ Comparar", "💬 Assistente", "🔎 Busca", "📊 Resultados",
                                       "🧪 Erros e avaliador"])
with aba0:
    aba_comparar()
with aba1:
    aba_assistente()
with aba2:
    aba_busca()
with aba3:
    aba_resultados()
with aba4:
    aba_erros()
