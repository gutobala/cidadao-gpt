"""Onde roda o embedding da busca (CIDADAO_BUSCA_DISPOSITIVO)."""

from cidadaogpt import config, densa


def test_dispositivo_segue_o_env(monkeypatch):
    # no notebook da demo (RTX 5050 de 8 GB), a busca roda no processador
    monkeypatch.setattr(config, "BUSCA_DISPOSITIVO", "cpu")
    assert densa.dispositivo() == "cpu"


def test_dispositivo_vazio_usa_gpu_se_houver(monkeypatch):
    import torch

    monkeypatch.setattr(config, "BUSCA_DISPOSITIVO", "")
    esperado = "cuda" if torch.cuda.is_available() else "cpu"
    assert densa.dispositivo() == esperado
