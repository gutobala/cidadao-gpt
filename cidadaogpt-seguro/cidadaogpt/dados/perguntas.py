"""Conjunto de referência: das planilhas ao eval/perguntas.jsonl.

Fluxo:
    1. python -m cidadaogpt.dados.perguntas modelo            # cria eval/modelo_perguntas.xlsx
    2. cada integrante preenche uma cópia (Excel ou Google Planilhas) e salva como perguntas_<nome>.xlsx
    3. python -m cidadaogpt.dados.perguntas importar eval/perguntas_*.xlsx [eval/perguntas_llm.csv]
       -> aplica eval/cortes_gabarito.csv, gera as versões "com ruído", divide validação/teste e grava
          eval/perguntas.jsonl
    4. python -m cidadaogpt.dados.perguntas validar
    5. python -m cidadaogpt.dados.perguntas revisao eval/perguntas_llm.csv   # planilha da revisão humana
    6. python -m cidadaogpt.dados.perguntas kappa revisao_..._ana.xlsx revisao_..._bruno.xlsx   # κ da revisão

A planilha da equipe (.xlsx) tem uma linha por pergunta-base, com as versões formal e informal,
o serviço escolhido numa lista e um fato por coluna. As perguntas geradas por LLM usam um CSV com
separador ; e as colunas: base_id; estrato (formal, informal, ruido); pergunta; servicos (ids
separados por |); fatos (separados por |); tem_resposta (s/n); origem (equipe ou llm); autor.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

from cidadaogpt import config
from cidadaogpt.avaliacao.estatistica import kappa
from cidadaogpt.dados.ruido import ruido

COLUNAS = ["base_id", "estrato", "pergunta", "servicos", "fatos", "tem_resposta", "origem", "autor"]
ESTRATOS = ("formal", "informal", "ruido")
# Cortes e encurtamentos de fatos do gabarito decididos depois da importação das planilhas (as planilhas da
# equipe não são alteradas). Colunas: base_id; fato (texto original); acao (cortar/encurtar); novo_texto; regra; motivo.
CORTES = config.DIR_EVAL / "cortes_gabarito.csv"
FRACAO_VALIDACAO = 0.20


# Planilha da equipe (.xlsx) ----------------------------------------------------

ABA_PERGUNTAS, ABA_SERVICOS = "Perguntas", "Serviços"
CELULA_NOME = "B2"          # nome de quem preenche
LINHA_CABECALHO = 4         # a linha seguinte é o exemplo; as perguntas começam depois dele
PRIMEIRA_LINHA = LINHA_CABECALHO + 2
N_LINHAS = 25
N_FATOS = 5
CABECALHO = (["Nº", "Pergunta formal", "Pergunta informal (como um cidadão escreveria)",
              "A ficha responde? (Sim/Não)", "Ficha que responde (escolha na lista)",
              "Outra ficha (só se a resposta precisar de duas)"]
             + [f"Resposta esperada — item {i}" for i in range(1, N_FATOS + 1)] + ["Observações"])
EXEMPLO = ["Ex.", "Como solicito o seguro-desemprego após ser demitido sem justa causa?",
           "fui mandado embora, como faço pra receber o dinheiro do desemprego", "Sim",
           "1045 – Solicitar o Seguro-Desemprego", "",
           "pode pedir pelo aplicativo Carteira de Trabalho Digital",
           "precisa do Requerimento do Seguro-Desemprego entregue pelo empregador",
           "o pedido é gratuito", "", "",
           "Linha de exemplo: não é importada. Escreva as suas a partir da linha 1."]

INSTRUCOES = [
    ("Como preencher a planilha de perguntas do CidadãoGPT-Seguro", "titulo"),
    ("Cada integrante escreve 12 perguntas, como um cidadão faria, e a resposta que um bom atendente daria, "
     "tirada da ficha oficial. As perguntas testam o assistente; as respostas esperadas são o gabarito que o "
     "avaliador usa para corrigi-lo. O restante do conjunto é gerado por IA e revisado pela equipe: as "
     "perguntas escritas por pessoas mostram se o assistente funciona com o jeito real de escrever.", ""),

    ("1. O que o assistente sabe (o escopo)", "secao"),
    ("O assistente só conhece as fichas oficiais (Cartas de Serviços do gov.br) de 4 órgãos federais, "
     "203 serviços ao todo:", ""),
    ("•  INSS (104 serviços): aposentadorias, BPC/LOAS, auxílio por incapacidade (antigo auxílio-doença), "
     "pensão por morte, salário-maternidade, auxílio-reclusão, certidão de tempo de contribuição, extrato "
     "do CNIS, empréstimo consignado, revisão e recurso de benefício, seguro-defeso do pescador.", ""),
    ("•  Ministério do Trabalho e Emprego (67): seguro-desemprego, abono salarial (PIS), Carteira de "
     "Trabalho Digital, vagas de emprego no Sine, denúncia trabalhista, eSocial do empregador doméstico.", ""),
    ("•  Ministério do Desenvolvimento e Assistência Social (31): Cadastro Único, Bolsa Família, Vale Gás, "
     "CRAS e CREAS, Carteira da Pessoa Idosa.", ""),
    ("•  Caixa (1): sacar o FGTS.", ""),
    ("O assistente NÃO sabe, e deve recusar: impostos e CPF (Receita Federal), passaporte (Polícia Federal), "
     "SUS e remédios, Enem e Fies, carteira de identidade, CNH, IPTU e outros assuntos de estados e "
     "prefeituras.", ""),

    ("2. Escreva as perguntas às cegas", "secao"),
    ("Na aba Perguntas, coloque seu nome na célula amarela (B2). Depois escreva todas as perguntas ANTES de "
     "abrir a aba Serviços ou o gov.br, como alguém que não sabe o nome oficial de nenhum serviço. Pense em "
     "situações reais: perdeu o emprego, a mãe idosa precisa de um benefício, um filho com deficiência, o "
     "Bolsa Família foi cortado.", ""),
    ("Cada pergunta tem duas versões, na mesma linha:", ""),
    ("•  formal: \"Como solicito o seguro-desemprego após ser demitido sem justa causa?\"", ""),
    ("•  informal, como no WhatsApp: \"fui mandado embora, como faço pra receber o dinheiro do desemprego\"", ""),
    ("A versão com erros de ortografia não precisa ser escrita: o programa gera sozinho.", ""),
    ("As versões formal e informal são a MESMA dúvida, com a mesma resposta.", ""),
    ("As 12 perguntas se dividem assim:", ""),
    ("•  8 que uma ficha responde. Ex.: \"fui mandado embora por justa causa por causa de falta, posso pegar o "
     "seguro desemprego\" (a ficha do Seguro-Desemprego diz que só tem direito quem foi demitido sem justa "
     "causa).", ""),
    ("•  2 sobre um serviço do escopo, mas pedindo um detalhe que a ficha NÃO traz. Ex.: \"por quantos dias "
     "recebo o salário-maternidade?\" (a ficha não diz a duração da licença). São as mais importantes: "
     "testam se o assistente admite que não sabe, em vez de responder de memória.", ""),
    ("•  2 de fora do escopo, sobre assuntos que não têm nada a ver com a base. Ex.: \"tem como parcelar o "
     "IPVA atrasado?\".", ""),
    ("Prefira serviços do INSS (metade da base) e do MDS; o Ministério do Trabalho já tem bastante pergunta.", ""),

    ("3. Para cada pergunta, veja se alguma ficha responde (só depois do passo 2)", "secao"),
    ("Procure na aba Serviços (Ctrl+F) a ficha do assunto e abra o link. Leia a ficha e pergunte-se: ela "
     "traz a informação que a pessoa pediu?", ""),
    ("•  Sim: escolha \"Sim\", escolha a ficha na lista da coluna \"Ficha que responde\" e preencha a "
     "resposta esperada (passo 4).", ""),
    ("•  Não, porque nenhuma ficha trata do assunto ou porque a ficha existe mas não traz o detalhe pedido: "
     "escolha \"Não\" e deixe o resto da linha em branco. Isso NÃO é um erro: são justamente as perguntas "
     "em que o assistente deve se recusar a responder.", ""),
    ("A lista só tem os 203 serviços do escopo. Se a pergunta é sobre outro órgão, ela não vai estar na "
     "lista, e o certo é marcar \"Não\".", ""),
    ("Cuidado com nomes parecidos: \"Atualizar Dados do Imposto de Renda\" é do INSS e serve só para quem "
     "recebe benefício. Não responde a \"como declaro o imposto de renda?\", que é da Receita (resposta: Não).", ""),

    ("4. Escreva a resposta esperada", "secao"),
    ("A resposta esperada é o que um bom atendente diria, dividida em itens curtos, um por coluna (de 1 a 5 "
     "itens). Cada item é copiado ou resumido da ficha, nunca da sua memória. O avaliador vai conferir se a "
     "resposta do assistente traz cada item.", ""),
    ("Anote só o que responde ao que foi perguntado. A mesma ficha gera itens diferentes para perguntas "
     "diferentes:", ""),
    ("•  \"como eu peço o seguro-desemprego?\" → os canais e os documentos: \"pode pedir pelo aplicativo "
     "Carteira de Trabalho Digital\"; \"precisa do Requerimento do Seguro-Desemprego entregue pelo "
     "empregador\"; \"o pedido é gratuito\".", ""),
    ("•  \"quanto tempo demora pra sair o seguro-desemprego?\" → só o prazo: \"entre 31 e 60 dias corridos\".", ""),
    ("•  \"até quando posso pedir o seguro-desemprego?\" → a ficha não diz o prazo para pedir. Resposta: Não, "
     "e o resto em branco.", ""),
    ("Cada item é um fato só, curto. Anote só o essencial: o avaliador exige todos os itens, então um item "
     "a mais, que nem foi perguntado, faz o assistente \"errar\" sem motivo. Não use links nem o passo a "
     "passo das telas (\"clique em…\", \"escolha o serviço…\"): basta \"o pedido é feito pelo Meu INSS\".", ""),
    ("Se travar, deixe a resposta esperada em branco: ela será preenchida a partir da ficha e você só "
     "confere.", ""),
    ("A linha \"Ex.\" no topo da aba Perguntas mostra uma linha preenchida. Ela não é importada.", ""),

    ("5. Entregue", "secao"),
    ("Salve como perguntas_<seu nome>.xlsx (por exemplo, perguntas_flavia.xlsx) e envie para quem está "
     "reunindo as planilhas da equipe. Cada planilha será conferida contra as fichas antes de entrar no "
     "teste; errar faz parte. Não mude os nomes das abas nem a ordem das colunas. Dúvidas e casos estranhos: "
     "escreva na coluna Observações.", ""),
]


def _servicos_para_lista(servicos: list[dict]) -> list[tuple[str, str, str, str]]:
    """(rótulo 'id – nome', órgão, nomes populares, link), ordenados por órgão e nome."""
    linhas = []
    for s in servicos:
        sid = s["id"].rsplit("/", 1)[-1]
        nome = " ".join((s.get("nome") or "").split())
        orgao = (s.get("orgao") or {}).get("nomeOrgao", "")
        populares = "; ".join(i.get("item", "").strip() for i in (s.get("nomesPopulares") or {}).get("item") or []
                              if i.get("item"))
        linhas.append((f"{sid} – {nome}", orgao, populares, s.get("url") or ""))
    return sorted(linhas, key=lambda l: (l[1], l[0].split(" – ", 1)[1].lower()))


def escrever_modelo(destino: Path, servicos: list[dict] | None = None) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    if servicos is None:
        from cidadaogpt.trechos import carregar_servicos

        servicos = carregar_servicos(config.snapshot())
    lista = _servicos_para_lista(servicos)
    negrito, quebra = Font(bold=True), Alignment(wrap_text=True, vertical="top")
    cinza = PatternFill("solid", fgColor="DDE4EE")

    wb = Workbook()
    ins = wb.active
    ins.title = "Instruções"
    ins.column_dimensions["A"].width = 120
    linha = 0
    for texto, tipo in INSTRUCOES:
        linha += 2 if tipo == "secao" else 1      # uma linha em branco antes de cada passo
        c = ins.cell(row=linha, column=1, value=texto)
        c.alignment = quebra
        # altura explícita: o Excel não ajusta sozinho e cortava a última linha dos parágrafos longos
        ins.row_dimensions[linha].height = 15 * max(1, -(-len(texto) // 95)) + (6 if tipo else 0)
        if tipo == "titulo":
            c.font = Font(bold=True, size=14)
        elif tipo == "secao":
            c.font = Font(bold=True, size=12)

    p = wb.create_sheet(ABA_PERGUNTAS)
    p["A1"] = "Perguntas do conjunto de referência — leia a aba Instruções antes de começar"
    p["A1"].font = Font(bold=True, size=12)
    p["A2"] = "Seu nome:"
    p["A2"].font = negrito
    p[CELULA_NOME].fill = PatternFill("solid", fgColor="FFF2CC")
    for col, titulo in enumerate(CABECALHO, 1):
        c = p.cell(row=LINHA_CABECALHO, column=col, value=titulo)
        c.font, c.fill, c.alignment = negrito, cinza, quebra
    larguras = [5, 45, 45, 14, 45, 35] + [34] * N_FATOS + [30]
    for col, largura in enumerate(larguras, 1):
        p.column_dimensions[p.cell(row=1, column=col).column_letter].width = largura
    exemplo_fonte, exemplo_fundo = Font(italic=True, color="595959"), PatternFill("solid", fgColor="F2F2F2")
    for col, valor in enumerate(EXEMPLO, 1):
        c = p.cell(row=LINHA_CABECALHO + 1, column=col, value=valor or None)
        c.font, c.fill, c.alignment = exemplo_fonte, exemplo_fundo, quebra
    primeira, ultima = PRIMEIRA_LINHA, PRIMEIRA_LINHA + N_LINHAS - 1
    for n, linha in enumerate(range(primeira, ultima + 1), 1):
        p.cell(row=linha, column=1, value=n)
        for col in range(2, len(CABECALHO) + 1):
            p.cell(row=linha, column=col).alignment = quebra
    p.freeze_panes = p.cell(row=primeira, column=2)

    sim_nao = DataValidation(type="list", formula1='"Sim,Não"', allow_blank=True)
    sim_nao.add(f"D{primeira}:D{ultima}")
    servico = DataValidation(type="list", formula1=f"='{ABA_SERVICOS}'!$A$2:$A${len(lista) + 1}",
                             allow_blank=True, showErrorMessage=True, errorTitle="Serviço",
                             error="Escolha um serviço da lista (aba Serviços).")
    servico.add(f"E{primeira}:F{ultima}")
    p.add_data_validation(sim_nao)
    p.add_data_validation(servico)

    s = wb.create_sheet(ABA_SERVICOS)
    for col, (titulo, largura) in enumerate([("Serviço (é o que aparece na lista)", 70), ("Órgão", 45),
                                             ("Também conhecido como", 50), ("Link da ficha", 60)], 1):
        c = s.cell(row=1, column=col, value=titulo)
        c.font, c.fill = negrito, cinza
        s.column_dimensions[c.column_letter].width = largura
    for linha in lista:
        s.append(list(linha))
    s.freeze_panes = "A2"
    s.auto_filter.ref = f"A1:D{len(lista) + 1}"

    wb.active = 0
    wb.save(destino)


def _apelido(nome: str) -> str:
    """'Flávia Paz' -> 'flavia': prefixo dos base_id de cada integrante."""
    ascii_ = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode()
    partes = re.findall(r"[a-z]+", ascii_.lower())
    return partes[0] if partes else ""


def ler_planilha_xlsx(caminho: Path) -> list[dict]:
    """Uma linha por pergunta-base -> uma pergunta por estrato preenchido (formal e informal)."""
    from openpyxl import load_workbook

    wb = load_workbook(caminho, data_only=True, read_only=True)
    aba = wb[ABA_PERGUNTAS]
    autor = str(aba[CELULA_NOME].value or "").strip()
    apelido = _apelido(autor)
    if not apelido:
        raise ValueError(f"{caminho.name}: preencha o nome na célula {CELULA_NOME} da aba {ABA_PERGUNTAS}")

    def texto(v) -> str:
        return " ".join(str(v).split()) if v is not None else ""

    saida = []
    for linha in aba.iter_rows(min_row=PRIMEIRA_LINHA, values_only=True):
        linha = list(linha) + [None] * (len(CABECALHO) - len(linha))
        n, formal, informal, responde, serv1, serv2 = linha[:6]
        formal, informal = texto(formal), texto(informal)
        if not (formal or informal) or not isinstance(n, (int, float)):
            continue                      # linha vazia ou de exemplo
        servicos = [m.group(1) for v in (serv1, serv2) if (m := re.match(r"\s*(\d+)", texto(v)))]
        fatos = [texto(f) for f in linha[6:6 + N_FATOS] if texto(f)]
        resp = texto(responde).lower()
        tem_resposta = (not resp.startswith("n")) if resp else bool(servicos)
        base_id = f"{apelido}{int(n):02d}"
        for estrato, pergunta in (("formal", formal), ("informal", informal)):
            if pergunta:
                saida.append({"base_id": base_id, "estrato": estrato, "pergunta": pergunta,
                              "servicos": servicos if tem_resposta else [], "fatos": fatos if tem_resposta else [],
                              "tem_resposta": tem_resposta, "origem": "equipe", "autor": autor})
    wb.close()
    return saida


# CSV (perguntas geradas por LLM) ------------------------------------------------

def ler_planilha(caminho: Path) -> list[dict]:
    if caminho.suffix.lower() == ".xlsx":
        return ler_planilha_xlsx(caminho)
    with caminho.open(encoding="utf-8-sig", newline="") as f:
        linhas = list(csv.DictReader(f, delimiter=";"))
    saida = []
    for l in linhas:
        if not (l.get("pergunta") or "").strip():
            continue
        saida.append({
            "base_id": l["base_id"].strip(), "estrato": l["estrato"].strip().lower().replace("ruído", "ruido"),
            "pergunta": l["pergunta"].strip(),
            "servicos": [s.strip() for s in (l.get("servicos") or "").split("|") if s.strip()],
            "fatos": [s.strip() for s in (l.get("fatos") or "").split("|") if s.strip()],
            "tem_resposta": (l.get("tem_resposta") or "s").strip().lower().startswith("s"),
            "origem": (l.get("origem") or "equipe").strip(), "autor": (l.get("autor") or "").strip(),
        })
    return saida


def aplicar_cortes(perguntas: list[dict], caminho: Path = CORTES) -> list[dict]:
    """Tira ou encurta fatos do gabarito conforme o arquivo de cortes. O fato é achado pelo texto exato;
    um corte que não acha o fato é erro (a planilha de origem mudou e o corte precisa ser revisto)."""
    if not caminho.exists():
        return perguntas
    regras: dict[str, dict[str, tuple[str, str]]] = defaultdict(dict)
    with caminho.open(encoding="utf-8-sig", newline="") as f:
        for linha in csv.DictReader(f, delimiter=";"):
            acao = linha["acao"].strip()
            if acao not in ("cortar", "encurtar"):
                raise ValueError(f"Ação desconhecida em {caminho.name}: {acao}")
            regras[linha["base_id"].strip()][linha["fato"].strip()] = (acao, (linha.get("novo_texto") or "").strip())
    achados, saida = set(), []
    for p in perguntas:
        regra = regras.get(p["base_id"])
        if regra:
            fatos = []
            for fato in p.get("fatos", []):
                acao, novo = regra.get(fato.strip(), ("manter", ""))
                if acao != "manter":
                    achados.add((p["base_id"], fato.strip()))
                if acao == "encurtar":
                    fatos.append(novo)
                elif acao == "manter":
                    fatos.append(fato)
            p = {**p, "fatos": fatos}
        saida.append(p)
    faltam = {(b, f) for b, r in regras.items() for f in r} - achados
    if faltam:
        raise ValueError(f"Cortes que não acharam o fato em {caminho.name}: {sorted(faltam)[:5]}")
    return saida


def completar_ruido(perguntas: list[dict]) -> list[dict]:
    """Para cada pergunta-base sem a versão com ruído, gera uma a partir da informal (ou da formal)."""
    por_base = defaultdict(dict)
    for p in perguntas:
        por_base[p["base_id"]][p["estrato"]] = p
    novas = []
    for base, versoes in por_base.items():
        if "ruido" in versoes:
            continue
        origem = versoes.get("informal") or versoes.get("formal")
        if origem:
            novas.append({**origem, "estrato": "ruido", "pergunta": ruido(origem["pergunta"], base),
                          "origem": origem["origem"] + "+regras"})
    return perguntas + novas


def na_validacao(base_id: str, semente: int = config.SEMENTE) -> bool:
    """Sorteio estável: depende só do código da pergunta-base e da semente.

    Incluir ou descartar outras perguntas na revisão não muda a partição desta, então uma
    pergunta usada para escolher o embedding ou o limiar nunca passa para o teste depois.
    A fração da validação fica perto de FRACAO_VALIDACAO, sem ser exata.
    """
    resumo = hashlib.sha256(f"{semente}:{base_id}".encode()).digest()
    return int.from_bytes(resumo[:8], "big") / 2 ** 64 < FRACAO_VALIDACAO


def dividir(perguntas: list[dict], semente: int = config.SEMENTE) -> list[dict]:
    """Partição por pergunta-base (as três versões ficam juntas), sorteada pelo código da pergunta."""
    for p in perguntas:
        p["particao"] = "validacao" if na_validacao(p["base_id"], semente) else "teste"
        p["id"] = f"{p['base_id']}-{p['estrato']}"
    return sorted(perguntas, key=lambda p: (p["base_id"], ESTRATOS.index(p["estrato"])))


def validar(perguntas: list[dict]) -> list[str]:
    from cidadaogpt.trechos import carregar_servicos

    ids_servicos = {s["id"].rsplit("/", 1)[-1] for s in carregar_servicos(config.snapshot())}
    problemas, vistos = [], set()
    por_base = defaultdict(set)
    for p in perguntas:
        if p["id"] in vistos:
            problemas.append(f"{p['id']}: id duplicado")
        vistos.add(p["id"])
        por_base[p["base_id"]].add(p["estrato"])
        if p["estrato"] not in ESTRATOS:
            problemas.append(f"{p['id']}: estrato inválido {p['estrato']!r}")
        if p["tem_resposta"]:
            if not p["servicos"]:
                problemas.append(f"{p['id']}: falta o serviço esperado")
            if not p["fatos"]:
                problemas.append(f"{p['id']}: falta o gabarito (fatos)")
            for s in p["servicos"]:
                if s not in ids_servicos:
                    problemas.append(f"{p['id']}: serviço {s} não existe no corpus")
    for base, estratos in por_base.items():
        if set(ESTRATOS) - estratos:
            problemas.append(f"{base}: faltam os estratos {sorted(set(ESTRATOS) - estratos)}")
    return problemas


# Revisão humana das perguntas geradas por LLM (.xlsx) ---------------------------

ABA_REVISAO = "Revisão"
CELULA_REVISOR = "B2"
LINHA_CABECALHO_REVISAO = 4
CRITERIOS = [
    "1. É uma dúvida que um cidadão real teria?",
    "2. A versão informal evita o nome oficial do serviço?",
    "3. Formal e informal têm a mesma dúvida, com as mesmas condições?",
    "4. A classificação está certa (a base responde ou não)?",
    "5. Cada item da resposta esperada está na ficha?",
]
DECISOES = ("Aceitar", "Corrigir", "Descartar")
CABECALHO_REVISAO = (["Nº", "A base responde?", "Pergunta formal", "Pergunta informal", "Ficha esperada",
                      "Link da ficha", "Resposta esperada (o avaliador exige todos os itens)"]
                     + CRITERIOS + ["Decisão", "O que corrigir (obrigatório se a decisão for Corrigir)"])
COL_DECISAO = CABECALHO_REVISAO.index("Decisão") + 1

INSTRUCOES_REVISAO = [
    ("Como revisar as perguntas geradas por IA", "titulo"),
    ("Cada linha é uma pergunta gerada por um LLM, nas versões formal e informal, com a ficha esperada e a "
     "resposta esperada (o gabarito). A revisão decide se ela entra no teste. Revise sozinho, sem combinar "
     "com o outro revisor: a concordância entre os dois (κ de Cohen) vai para o artigo.", ""),
    ("1. Escreva seu nome na célula amarela (B2) da aba Revisão.", ""),
    ("2. Para cada linha, abra a ficha pelo link e responda os cinco critérios (Sim ou Não):", ""),
    ("•  1: alguém que precisa do serviço perguntaria isso? Uma curiosidade que ninguém teria é Não.", ""),
    ("•  2: a versão informal fala como o cidadão, sem o nome oficial do serviço? A formal pode citar o nome.", ""),
    ("•  3: as duas versões pedem a mesma coisa? Se a informal perde uma condição que está na formal "
     "(idade, tipo de benefício, quem pede), é Não.", ""),
    ("•  4: com resposta, a ficha traz mesmo a informação pedida? Sem resposta, nenhuma ficha a traz? Procure "
     "o assunto nas fichas do mesmo órgão, não só na ficha indicada.", ""),
    ("•  5: cada item da resposta esperada está escrito na ficha, sem nada da memória do LLM? Nas perguntas "
     "sem resposta na base, escolha \"Não se aplica\".", ""),
    ("3. Escolha a decisão:", ""),
    ("•  Aceitar: entra como está (os cinco critérios são Sim ou Não se aplica).", ""),
    ("•  Corrigir: entra depois de uma correção. Escreva na última coluna o que mudar.", ""),
    ("•  Descartar: não entra (ex.: dúvida irreal, ou pergunta sem conserto).", ""),
    ("4. Salve com o seu nome no fim do arquivo (ex.: revisao_perguntas_llm_chatgpt_flavia.xlsx). Não mude a "
     "ordem das colunas nem o nome das abas: o κ é calculado a partir da coluna Decisão.", ""),
]


def escrever_revisao(perguntas: list[dict], destino: Path, servicos: list[dict] | None = None) -> None:
    """Planilha para a revisão humana de perguntas geradas por LLM: uma linha por pergunta-base."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    if servicos is None:
        from cidadaogpt.trechos import carregar_servicos

        servicos = carregar_servicos(config.snapshot())
    fichas = {s["id"].rsplit("/", 1)[-1]: (" ".join((s.get("nome") or "").split()), s.get("url") or "")
              for s in servicos}
    bases: dict[str, dict] = {}
    for p in perguntas:
        bases.setdefault(p["base_id"], {"tem_resposta": p["tem_resposta"], "servicos": p["servicos"],
                                        "fatos": p["fatos"]})[p["estrato"]] = p["pergunta"]

    negrito, quebra = Font(bold=True), Alignment(wrap_text=True, vertical="top")
    cinza, amarelo = PatternFill("solid", fgColor="DDE4EE"), PatternFill("solid", fgColor="FFF2CC")
    wb = Workbook()
    ins = wb.active
    ins.title = "Como revisar"
    ins.column_dimensions["A"].width = 120
    for linha, (texto, tipo) in enumerate(INSTRUCOES_REVISAO, 1):
        c = ins.cell(row=linha, column=1, value=texto)
        c.alignment = quebra
        ins.row_dimensions[linha].height = 15 * max(1, -(-len(texto) // 95)) + (6 if tipo else 0)
        if tipo == "titulo":
            c.font = Font(bold=True, size=14)

    r = wb.create_sheet(ABA_REVISAO)
    r["A1"] = "Revisão das perguntas geradas por IA — leia a aba Como revisar antes de começar"
    r["A1"].font = Font(bold=True, size=12)
    r["A2"] = "Revisor(a):"
    r["A2"].font = negrito
    r[CELULA_REVISOR].fill = amarelo
    for col, titulo in enumerate(CABECALHO_REVISAO, 1):
        c = r.cell(row=LINHA_CABECALHO_REVISAO, column=col, value=titulo)
        c.font, c.alignment = negrito, quebra
        c.fill = amarelo if col > 7 else cinza
    for col, largura in enumerate([8, 10, 45, 45, 32, 30, 45] + [14] * len(CRITERIOS) + [12, 40], 1):
        r.column_dimensions[r.cell(row=1, column=col).column_letter].width = largura
    r.row_dimensions[LINHA_CABECALHO_REVISAO].height = 75

    primeira = LINHA_CABECALHO_REVISAO + 1
    for linha, (base, b) in enumerate(sorted(bases.items()), primeira):
        nomes = "\n".join(f"{s} – {fichas.get(s, ('?', ''))[0]}" for s in b["servicos"])
        links = "\n".join(fichas.get(s, ("", ""))[1] for s in b["servicos"])
        valores = [base, "Sim" if b["tem_resposta"] else "Não", b.get("formal", ""), b.get("informal", ""),
                   nomes or "—", links or "—", "\n".join(f"{i}. {f}" for i, f in enumerate(b["fatos"], 1)) or "—"]
        for col, v in enumerate(valores, 1):
            r.cell(row=linha, column=col, value=v).alignment = quebra
        for col in range(len(valores) + 1, len(CABECALHO_REVISAO) + 1):
            r.cell(row=linha, column=col).alignment = quebra
    ultima = primeira + max(len(bases), 1) - 1
    r.freeze_panes = r.cell(row=primeira, column=3)

    col_c1, col_c5 = 8, 7 + len(CRITERIOS)
    letra = lambda col: r.cell(row=1, column=col).column_letter
    criterio = DataValidation(type="list", formula1='"Sim,Não"', allow_blank=True)
    criterio.add(f"{letra(col_c1)}{primeira}:{letra(col_c5 - 1)}{ultima}")
    criterio5 = DataValidation(type="list", formula1='"Sim,Não,Não se aplica"', allow_blank=True)
    criterio5.add(f"{letra(col_c5)}{primeira}:{letra(col_c5)}{ultima}")
    decisao = DataValidation(type="list", formula1='"' + ",".join(DECISOES) + '"', allow_blank=True,
                             showErrorMessage=True, errorTitle="Decisão", error="Escolha Aceitar, Corrigir ou Descartar.")
    decisao.add(f"{letra(COL_DECISAO)}{primeira}:{letra(COL_DECISAO)}{ultima}")
    for dv in (criterio, criterio5, decisao):
        r.add_data_validation(dv)
    r.auto_filter.ref = f"A{LINHA_CABECALHO_REVISAO}:{letra(len(CABECALHO_REVISAO))}{ultima}"
    wb.active = 1
    wb.save(destino)


def _ler_decisoes(caminho: Path) -> dict[str, str]:
    """id da pergunta -> decisão do revisor, de uma planilha de revisão (.xlsx) ou de um CSV id;decisao."""
    if caminho.suffix.lower() == ".xlsx":
        from openpyxl import load_workbook

        wb = load_workbook(caminho, data_only=True, read_only=True)
        decisoes = {}
        for linha in wb[ABA_REVISAO].iter_rows(min_row=LINHA_CABECALHO_REVISAO + 1, values_only=True):
            if linha and linha[0] and len(linha) >= COL_DECISAO and linha[COL_DECISAO - 1]:
                decisoes[str(linha[0]).strip()] = str(linha[COL_DECISAO - 1]).strip().lower()
        wb.close()
        return decisoes
    with caminho.open(encoding="utf-8-sig", newline="") as f:
        return {l["id"]: l["decisao"].strip().lower() for l in csv.DictReader(f, delimiter=";")}


def kappa_revisao(arquivos: list[Path]) -> dict:
    """κ entre dois revisores, nas perguntas que os dois decidiram. Aceita a planilha de revisão (.xlsx,
    coluna Decisão) ou um CSV com as colunas id;decisao (ex.: aceita/rejeita, ou o serviço correto)."""
    a, b = _ler_decisoes(arquivos[0]), _ler_decisoes(arquivos[1])
    comuns = sorted(set(a) & set(b))
    k = kappa([a[i] for i in comuns], [b[i] for i in comuns])
    return {"kappa": k, "n": len(comuns), "revisores": [arquivos[0].stem, arquivos[1].stem]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Conjunto de referência")
    sub = parser.add_subparsers(dest="comando", required=True)
    sub.add_parser("modelo")
    imp = sub.add_parser("importar")
    imp.add_argument("planilhas", nargs="+", type=Path)
    sub.add_parser("validar")
    kp = sub.add_parser("kappa")
    kp.add_argument("revisoes", nargs=2, type=Path)
    rv = sub.add_parser("revisao", help="planilha de revisão humana de um CSV de perguntas geradas por LLM")
    rv.add_argument("csv", type=Path)
    rv.add_argument("--saida", type=Path)
    args = parser.parse_args()

    if args.comando == "modelo":
        destino = config.DIR_EVAL / "modelo_perguntas.xlsx"
        escrever_modelo(destino)
        print(f"Modelo de planilha em {destino}")
    elif args.comando == "importar":
        # O terminal do Windows não expande "perguntas_*.xlsx": expande aqui.
        planilhas = [a for c in args.planilhas
                     for a in (sorted(c.parent.glob(c.name)) if "*" in c.name else [c])]
        print("Planilhas:", ", ".join(p.name for p in planilhas))
        perguntas = [p for c in planilhas for p in ler_planilha(c)]
        perguntas = dividir(completar_ruido(aplicar_cortes(perguntas)))
        config.PERGUNTAS.write_text("\n".join(json.dumps(p, ensure_ascii=False) for p in perguntas) + "\n",
                                    encoding="utf-8")
        n_val = sum(p["particao"] == "validacao" for p in perguntas)
        print(f"{len(perguntas)} perguntas gravadas em {config.PERGUNTAS} ({n_val} na validação)")
        for problema in validar(perguntas):
            print("  atenção:", problema)
    elif args.comando == "validar":
        from cidadaogpt.avaliacao.metricas import ler_jsonl

        problemas = validar(ler_jsonl(config.PERGUNTAS))
        print("\n".join(problemas) if problemas else "Conjunto válido.")
    elif args.comando == "revisao":
        destino = args.saida or args.csv.with_name(f"revisao_{args.csv.stem}.xlsx")
        escrever_revisao(ler_planilha(args.csv), destino)
        print(f"Planilha de revisão em {destino}")
    elif args.comando == "kappa":
        r = kappa_revisao(args.revisoes)
        (config.DIR_EVAL / "kappa_perguntas.json").write_text(json.dumps(r, ensure_ascii=False, indent=1),
                                                             encoding="utf-8")
        print(f"κ = {r['kappa']:.3f} (n = {r['n']})")


if __name__ == "__main__":
    main()
