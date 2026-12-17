"""Roda o experimento com os prompts do commit 6df7099 (antes dos ajustes de 07/12/2026).

Só os textos dos prompts mudam; busca, entrega, código e modelos são os atuais.
Uso (de dentro de cidadaogpt-seguro/): python <este arquivo> --execucao ... --bracos C3 --particao validacao
"""
import ast
import subprocess
import sys

COMMIT = "6df7099"


def constantes(caminho: str, nomes: tuple[str, ...]) -> dict[str, str]:
    fonte = subprocess.run(["git", "show", f"{COMMIT}:cidadaogpt-seguro/{caminho}"], capture_output=True,
                           text=True, encoding="utf-8", check=True).stdout
    achadas = {}
    for no in ast.parse(fonte).body:
        if isinstance(no, ast.Assign) and len(no.targets) == 1 and getattr(no.targets[0], "id", None) in nomes:
            achadas[no.targets[0].id] = ast.literal_eval(no.value)
    faltam = set(nomes) - set(achadas)
    if faltam:
        raise SystemExit(f"Não achei {faltam} em {caminho}")
    return achadas


from cidadaogpt import geracao, reescrita, verificacao  # noqa: E402

for modulo, caminho, nomes in [
    (geracao, "cidadaogpt/geracao.py", ("PERSONA", "REGRAS_RAG", "REGRAS_C1", "EXEMPLOS_FEW_SHOT", "REVISAO")),
    (reescrita, "cidadaogpt/reescrita.py", ("INSTRUCOES",)),
    (verificacao, "cidadaogpt/verificacao.py", ("PLANEJAR", "EXECUTAR", "COMPARAR")),
]:
    for nome, texto in constantes(caminho, nomes).items():
        if getattr(modulo, nome) != texto:
            print(f"prompt antigo: {modulo.__name__}.{nome}", flush=True)
        setattr(modulo, nome, texto)

from cidadaogpt import experimento  # noqa: E402

sys.argv = ["experimento", *sys.argv[1:]]
experimento.main()
