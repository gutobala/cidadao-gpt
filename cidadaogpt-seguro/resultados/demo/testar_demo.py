"""5 perguntas da demo: C3 × gpt-4.1-mini (C1 zero-shot), com uma C4 antes para testar a troca na GPU."""
import json, sys, time
sys.stdout.reconfigure(encoding="utf-8")
import torch
from cidadaogpt.llm import OpenAILLM
from cidadaogpt.pipeline import Assistente

def responder_na_tela(a, pergunta, condicao, **kw):  # cópia do helper de app/app.py
    a.liberar_aberto()
    if condicao not in ("C4-base", "C4"):
        return a.responder(pergunta, condicao, **kw)
    preparo = a.preparar(pergunta, condicao, **kw)
    a.liberar_busca()
    return a.concluir(preparo)

lim = json.load(open("resultados/principal/analise.json", encoding="utf-8"))["escolhas_validacao"]["limiar"]
nosso = Assistente(limiar_recuperacao=lim["recuperacao"], limiar_verificacao=lim["verificacao"])
chatbot = Assistente(comercial=OpenAILLM("gpt-4.1-mini"))
perguntas = {
    "gustavo04": "como posso fazer os cursos de graça do ministério do trabalho, para aprender sobre TI",
    "aliendres13": "a firma onde eu trabalhei fechou e meu registro tá errado no CAGED, como eu arrumo isso?",
    "gpt62": "Tô morando na rua e preciso tirar meus documentos, mas não tenho endereço pra colocar neles. Tem algum lugar que possa me ajudar?",
    "gpt60": "Aprovaram minha aposentadoria, mas ainda não recebi nada dela nem saquei o fundo de garantia ou o PIS/PASEP. Posso voltar atrás?",
    "gpt50": "Meu pai morreu e descontavam dinheiro de uma associação da aposentadoria dele. Sou herdeiro, mas não cheguei a me cadastrar pra provar isso. Agora em dezembro de 2026 ainda dá pra pedir o dinheiro de volta?",
}
saida = []
t = time.perf_counter()
c4 = responder_na_tela(nosso, perguntas["gpt62"], "C4", reescrita=True)
print(f"[C4 antes, para testar a troca] {time.perf_counter() - t:.0f} s, erro={c4.erro}, respondeu={c4.respondeu}")
total = c4.custo_usd() or 0
for i, (pid, q) in enumerate(perguntas.items(), 1):
    torch.cuda.reset_peak_memory_stats()
    t = time.perf_counter(); c3 = responder_na_tela(nosso, q, "C3", reescrita=True); t3 = time.perf_counter() - t
    t = time.perf_counter(); g = chatbot.responder(q, "C1", variante_c1="zero-shot"); tg = time.perf_counter() - t
    total += (c3.custo_usd() or 0) + (g.custo_usd() or 0)
    saida.append({"id": pid, "pergunta": q, "c3": c3.mensagem, "c3_respondeu": c3.respondeu, "c3_s": round(t3, 1),
                  "c3_erro": c3.erro, "gpt": g.resposta, "gpt_s": round(tg, 1), "pico_gb": round(torch.cuda.max_memory_allocated() / 2**30, 2)})
    print(f"[{i}] {pid}: C3 {t3:.0f} s (respondeu={c3.respondeu}, erro={c3.erro}), GPT {tg:.0f} s, pico {saida[-1]['pico_gb']} GB")
json.dump(saida, open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print(f"Custo total estimado: US$ {total:.4f}")
