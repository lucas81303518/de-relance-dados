"""O que mudou em cada item: preço, atributos e passivas."""

import re
from dataclasses import replace

from .fatos import Comparador, Fato, trocou
from .formulas import Fonte, SemConta
from .textos import (
    ATIVA,
    GERAIS,
    MELHOR_MAIS,
    MELHOR_MENOS,
    NAO_SEI,
    OUTRO_MODO,
    inteiro,
    mostras,
)

MAPA = "11"  # Summoner's Rift
_ATRIBUTO = re.compile(r"<attention>\s*([\d.,]+)(%?)\s*</attention>\s*(?:de )?([^<]+)")
_REFERENCIA = re.compile(r"@([\w{}]+)(?:\*(-?[\d.]+))?@")


def da_loja(item: dict) -> bool:
    """Item de verdade do Summoner's Rift: fora as versões de outros modos e as de campeão."""
    return bool(
        item.get("maps", {}).get(MAPA)
        and not item["name"].startswith("<")
        and not item.get("requiredChampion")
        and not item.get("requiredAlly")
    )


def do_mapa(itens: dict) -> dict[str, dict]:
    return {
        codigo: item for codigo, item in itens.items() if int(codigo) < 100000 and da_loja(item)
    }


def atributos(item: dict) -> dict[str, tuple[float, str]]:
    """{"Armadura": (50, "")}, do quadro de atributos da descrição oficial."""
    quadro = re.search(r"<stats>(.*?)</stats>", item.get("description") or "", re.DOTALL)
    achados = {}
    for numero, unidade, nome in _ATRIBUTO.findall(quadro[1] if quadro else ""):
        achados[nome.strip()] = (float(numero.replace(",", ".")), unidade)
    return achados


def fonte(objeto: dict) -> Fonte:
    # Aqui a lista antiga tem um valor só por efeito; nas habilidades, um por posto.
    efeitos = [{"value": [valor]} for valor in objeto.get("mEffectAmount") or ()]
    return Fonte(objeto.get("mDataValues"), objeto.get("mItemCalculations"), efeitos)


def texto(codigo: str, objeto: dict, textos: dict) -> str:
    dica = (objeto.get("mItemDataClient") or {}).get("mTooltipData") or {}
    chaves = dica.get("mLocKeys") or {}
    passivas = inteiro(textos, chaves.get("keyTooltip") or f"item_{codigo}_tooltip")
    ativa = inteiro(textos, chaves.get("keyActive"))
    return "<br>".join(parte for parte in (passivas, ativa) if parte)


def _atributos(antes: dict, depois: dict) -> list[Fato]:
    fatos = []
    velhos, novos = atributos(antes), atributos(depois)
    for nome in [*novos, *(nome for nome in velhos if nome not in novos)]:
        if nome not in velhos:
            valor, unidade = novos[nome]
            fatos.append(Fato(f"Agora dá {valor:g}{unidade} de {nome}".replace(".", ","), 1))
        elif nome not in novos:
            valor, unidade = velhos[nome]
            fatos.append(Fato(f"Não dá mais {valor:g}{unidade} de {nome}".replace(".", ","), -1))
        elif velhos[nome][1] == novos[nome][1]:
            (velho, unidade), (novo, _) = velhos[nome], novos[nome]
            fatos.append(trocou(nome, [velho], [novo], MELHOR_MAIS, unidade))
    return [fato for fato in fatos if fato]


def _desdobrar(mostra, objeto: dict, comparador: Comparador) -> list[tuple]:
    """Número com uma versão corpo a corpo e outra à distância vira dois."""
    dupla = next(
        (
            conta
            for nome, conta in (objeto.get("StringCalculations") or {}).items()
            if nome.lower() == mostra.nome.lower()
        ),
        None,
    )
    if dupla is None:
        contas = (f.conta(mostra.nome) or {} for f in (comparador.antes, comparador.depois))
        if any(conta.get("mRangedMultiplier") for conta in contas):
            return [(mostra, "corpo a corpo"), (mostra, "à distância")]
        return [(mostra, "")]
    achadas = []
    for campo, quem in (("MeleeResult", "corpo a corpo"), ("RangedResult", "à distância")):
        if referencia := _REFERENCIA.fullmatch(dupla.get(campo) or ""):
            fator = mostra.fator * float(referencia[2] or 1)
            achadas.append((replace(mostra, nome=referencia[1], fator=fator), quem))
    return achadas


def _passivas(codigo, antes: dict, depois: dict, textos: dict) -> tuple[list[Fato], list[str]]:
    fatos, avisos, explicados, sem_nome = [], [], set(), set()
    velha, nova = fonte(antes), fonte(depois)
    comparador = Comparador(velha, nova, 1)
    for mostra in mostras(texto(codigo, depois, textos)):
        for um, quem in _desdobrar(mostra, depois, comparador):
            velha.de_longe = nova.de_longe = quem == "à distância"
            if um.nome.lower() in GERAIS - {"cooldown"} or not nova.tem(um.nome):
                continue
            if not velha.tem(um.nome):
                avisos.append(f"{um.nome} é novo no texto")
                sem_nome.add("novo")
                continue
            mudaram = comparador.mudou_em(um.nome, um.nome)
            if velha.conta(um.nome) != nova.conta(um.nome):
                mudaram = mudaram | {f"conta:{um.nome}"}
            mudaram = {(quem, nome) for nome in mudaram if not OUTRO_MODO.search(nome)}
            mudaram -= explicados
            if not mudaram:
                continue
            onde = f"de {mostra.parte}" if mostra.parte else "da passiva"
            if mostra.parte == ATIVA:
                onde = "da ativa"
            if quem:
                onde = f"{onde} ({quem})"
            try:
                novos, sobrou = comparador.comparar(um.nome, um.fator, um, um.rotulo, onde)
            except SemConta as erro:
                avisos.append(f"{um.nome}: {erro}")
                continue
            for fato in novos:
                if all(fato.texto != outro.texto for outro in fatos):
                    fatos.append(fato)
            if sobrou:
                avisos.append(f"{um.nome}: {sobrou}")
                sem_nome |= {("sobrou", um.nome)} if novos else mudaram
            if novos:
                explicados |= mudaram
    if sem_nome - explicados:
        fatos.append(Fato("Outras mudanças na passiva", NAO_SEI))
    for dado in velha.dados.keys() & nova.dados.keys():
        mudou = velha.dados[dado] != nova.dados[dado]
        if mudou and not any(dado == nome for _, nome in explicados):
            avisos.append(
                f"{dado} {velha.dados[dado]} -> {nova.dados[dado]}, que nenhum texto mostra"
            )
    return fatos, avisos


def comparar(
    codigo: str, antes: dict, depois: dict, bin_antes: dict, bin_depois: dict, textos: dict
) -> tuple[list[Fato], list[str]]:
    """`antes` e `depois` são do Data Dragon; os `bin`, dos arquivos do jogo."""
    fatos = []
    if preco := trocou("Preço", [antes["gold"]["total"]], [depois["gold"]["total"]], MELHOR_MENOS):
        fatos.append(Fato(f"{preco.texto} de ouro", preco.sentido))
    if sorted(antes.get("from") or ()) != sorted(depois.get("from") or ()):
        fatos.append(Fato("Receita: os componentes mudaram", NAO_SEI))
    fatos += _atributos(antes, depois)
    passivas, avisos = _passivas(codigo, bin_antes, bin_depois, textos)
    return fatos + passivas, avisos
