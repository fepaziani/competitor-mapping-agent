import pytest

from mapper.checks import agrees, dedupe, grounded, normalise
from mapper.model import Attribute, Candidate

MONEY = Attribute("visit_fee_brl", "money", "", "generic")


def test_a_quote_must_be_on_the_page():
    page = "Visita técnica: R$ 90,00, descontada do valor do conserto."
    assert grounded("Visita técnica: R$ 90,00", page)
    assert grounded("visita tecnica: r$ 90,00", page)            # case and accents do not matter
    assert not grounded("Atendimento 24 horas, inclusive feriados", page)


def test_the_value_must_agree_with_the_quote():
    assert agrees(MONEY, 90, "Visita técnica: R$ 90,00")
    assert not agrees(MONEY, 60, "Visita técnica grátis para clientes do plano anual.")


@pytest.mark.parametrize("kind,raw,expected", [
    ("phone", "+55 19 99876-5432", "(19) 99876-5432"),
    ("phone", "1932324545", "(19) 3232-4545"),
    ("cnpj", "12345678000195", "12.345.678/0001-95"),
    ("money", "a partir de R$ 1.350,00", 1350.0),
    ("boolean", "Sim", True),
    ("list", "Pix, cartão e boleto", ["Pix", "cartão", "boleto"]),
])
def test_normalise(kind, raw, expected):
    assert normalise(kind, raw) == expected


@pytest.mark.parametrize("kind,raw", [("cnpj", "12345678000100"), ("phone", "123"), ("money", "grátis")])
def test_normalise_rejects(kind, raw):
    with pytest.raises(ValueError):
        normalise(kind, raw)


def test_dedupe_drops_aggregators_and_repeats():
    found = [Candidate("Polo Norte", "https://polonorte.example/"),
             Candidate("Polo Norte Refrigeração", "https://www.polonorte.example/"),
             Candidate("Lista de técnicos", "https://www.getninjas.com.br/campinas"),
             Candidate("Frio Certo", "https://friocerto.example/")]
    kept, dropped = dedupe(found, ["getninjas.com.br"])
    assert [c.name for c in kept] == ["Polo Norte", "Frio Certo"]
    assert len(dropped) == 2
