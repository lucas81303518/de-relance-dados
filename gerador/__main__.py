"""Vê se saiu patch e escreve o arquivo dele.

    python -m gerador                      # o patch mais novo, se ainda não estiver feito
    python -m gerador --patch 16.23        # um patch escolhido
    python -m gerador --todos 3            # os três mais novos

Escreve `formato-1/<patch>.json`. O que precisa dos olhos de uma pessoa vai para `--avisos`.
"""

import argparse
import hashlib
import json
import logging
import re
import sys
import tempfile
from pathlib import Path

from . import campeoes, itens, regras
from .fatos import NOVO, Fato, sentido_geral
from .fontes import Fontes, Patch, SemArquivo

log = logging.getLogger("gerador")

FORMATO = 1
_AQUI = Path(__file__).parent
_MAX_FATOS = 30
_MAX_FALHAS = 0.2  # daí em diante o problema é do gerador, não de um campeão
_MAIOR_TEXTO = 200
_MAIOR_ARQUIVO = 256 * 1024
_SENTIDOS = {1: "fortalecido", -1: "enfraquecido", 0: "ajustado"}
# Uma lista só de números numa linha: sem isso, cada número das habilidades ocupava uma.
_SO_NUMEROS = re.compile(r"\[\n\s*(-?[\d.]+(?:,\n\s*-?[\d.]+)*)\n\s*\]")


def _receita() -> str:
    """Muda quando o gerador ou a tabela à mão muda: aí vale gerar de novo."""
    conta = hashlib.sha256()
    for arquivo in sorted(_AQUI.glob("*.*")):
        if arquivo.suffix in (".py", ".json"):
            conta.update(arquivo.read_bytes().replace(b"\r\n", b"\n"))
    return conta.hexdigest()[:16]


def _entrada(nome: str, fatos: list[Fato], sentido: str = "") -> dict:
    return {
        "nome": nome,
        "sentido": sentido or sentido_geral(fatos),
        "fatos": [{"texto": f.texto, "sentido": _SENTIDOS[f.sentido]} for f in fatos[:_MAX_FATOS]],
    }


def _para_revisar(fatos: list[Fato], avisos: list[str]) -> list[str]:
    """Tudo, se o arquivo diz "Outras mudanças"; senão, só os números que nenhum texto mostra."""
    if any(f.texto.startswith("Outras mudanças") for f in fatos):
        return avisos
    return [aviso for aviso in avisos if aviso.endswith("que nenhum texto mostra")]


def _mudancas_dos_campeoes(antes: Patch, depois: Patch) -> tuple[dict, dict[str, list[str]]]:
    mudancas, duvidas, falhas = {}, {}, 0
    for id_, campeao in sorted(depois.campeoes.items()):
        if id_ not in antes.campeoes:
            mudancas[str(id_)] = _entrada(campeao["name"], [], NOVO)
            continue
        try:
            velho, novo = (p.campeao(campeao["alias"]) for p in (antes, depois))
            if velho == novo:
                continue
            fatos, avisos = campeoes.comparar(velho, novo, antes.textos, depois.textos)
        except (SemArquivo, KeyError, TypeError, ValueError, AttributeError, IndexError) as erro:
            log.warning("%s não pôde ser comparado: %r", campeao["name"], erro)
            duvidas[campeao["name"]] = [f"não pôde ser comparado: {erro!r}"]
            falhas += 1
            continue
        if fatos:
            mudancas[str(id_)] = _entrada(campeao["name"], fatos)
        if avisos := _para_revisar(fatos, avisos):
            duvidas[campeao["name"]] = avisos
    if falhas > len(depois.campeoes) * _MAX_FALHAS:
        raise RuntimeError(f"{falhas} campeões não puderam ser comparados")
    return mudancas, duvidas


def _mudancas_dos_itens(antes: Patch, depois: Patch) -> tuple[dict, dict[str, list[str]]]:
    mudancas, duvidas = {}, {}
    velhos, novos = itens.do_mapa(antes.itens), itens.do_mapa(depois.itens)
    if not novos:
        raise RuntimeError("o patch veio sem itens")
    for codigo, item in sorted(novos.items(), key=lambda par: int(par[0])):
        if codigo not in velhos:
            mudancas[codigo] = _entrada(item["name"], [], NOVO)
            continue
        velho, novo = (p.itens_do_jogo.get(f"Items/{codigo}") or {} for p in (antes, depois))
        fatos, avisos = itens.comparar(codigo, velhos[codigo], item, velho, novo, depois.textos)
        if fatos:
            mudancas[codigo] = _entrada(item["name"], fatos)
        if avisos := _para_revisar(fatos, avisos):
            duvidas[item["name"]] = avisos
    return mudancas, duvidas


def gerar(antes: Patch, depois: Patch, manual: dict) -> tuple[dict, list[str]]:
    """O conteúdo do arquivo e os avisos para revisão."""
    dos_campeoes, duvidas = _mudancas_dos_campeoes(antes, depois)
    dos_itens, outras = _mudancas_dos_itens(antes, depois)
    mudancas = {"campeoes": dos_campeoes, "itens": dos_itens}
    avisos = regras.conferir(antes, depois, manual, mudancas)
    for nome, partes in (duvidas | outras).items():
        avisos.append(
            f"{nome}: mudou algo que o texto do jogo não explica ({'; '.join(partes[:4])})."
        )
    conteudo = {
        "formato": FORMATO,
        "patch": depois.numero,
        "anterior": antes.numero,
        "desde": depois.desde,
        "proximos": regras.proximos(depois, manual),
        "origem": {"jogo": depois.montagem, "anterior": antes.montagem, "receita": _receita()},
        "regras": regras.montar(depois, manual),
        "mudancas": mudancas,
    }
    return conteudo, avisos


def _por_patch(versoes: list[str]) -> list[str]:
    """Uma versão por patch, a mais nova: 16.24.2 no lugar de 16.24.1."""
    por_patch = {}
    for versao in versoes:
        por_patch.setdefault(".".join(versao.split(".")[:2]), versao)
    return list(por_patch.values())


def _ler(arquivo: Path) -> dict:
    return json.loads(arquivo.read_text("utf8")) if arquivo.exists() else {}


def _conferir(conteudo: dict) -> None:
    """O app recusa o arquivo inteiro se algo passar do limite: melhor falhar aqui, à vista."""

    def textos(parte):
        if isinstance(parte, str):
            yield parte
        elif isinstance(parte, dict | list):
            for dentro in (*parte, *parte.values()) if isinstance(parte, dict) else parte:
                yield from textos(dentro)

    for texto in textos({chave: conteudo[chave] for chave in ("regras", "mudancas")}):
        if len(texto) > _MAIOR_TEXTO or not texto.isprintable() or set(texto) & set("<>"):
            raise RuntimeError(f"texto que o app não aceita: {texto[:80]!r}")
    tabelas = ("curam_muito", "grupos", "dao_escudo", "efeitos", "monstros", "objetivos")
    tabelas += ("corta_cura", "contra_controle", "tracos")
    if vazias := [nome for nome in tabelas if not conteudo["regras"][nome]]:
        raise RuntimeError(f"tabela vazia: {', '.join(vazias)}")
    if not all(conteudo["regras"]["habilidades"].values()):
        raise RuntimeError("tabela vazia: habilidades")
    if not conteudo["regras"]["particularidades"]:
        raise RuntimeError("tabela vazia: particularidades")


def _numa_linha(achado: re.Match) -> str:
    return "[" + ", ".join(numero.strip() for numero in achado[1].split(",")) + "]"


def _gravar(arquivo: Path, conteudo: dict) -> None:
    _conferir(conteudo)
    texto = json.dumps(conteudo, ensure_ascii=False, indent=1) + "\n"
    texto = _SO_NUMEROS.sub(_numa_linha, texto)
    if len(texto.encode()) > _MAIOR_ARQUIVO:
        raise RuntimeError("o arquivo passou do tamanho que o app aceita")
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_text(texto, "utf8", newline="\n")


def main(argumentos: list[str] | None = None) -> int:
    opcoes = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    opcoes.add_argument("--patch", help="um patch escolhido, como 16.23")
    opcoes.add_argument("--todos", type=int, default=1, metavar="N", help="os N mais novos")
    opcoes.add_argument("--saida", type=Path, default=Path(), help="onde fica formato-1/")
    opcoes.add_argument("--pasta", type=Path, help="onde guardar o que foi baixado")
    opcoes.add_argument("--avisos", type=Path, help="arquivo para a lista de revisão")
    escolhas = opcoes.parse_args(argumentos)
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)

    manual = json.loads((_AQUI / "manual.json").read_text("utf8"))
    with tempfile.TemporaryDirectory() as temporaria:
        fontes = Fontes(escolhas.pasta or Path(temporaria))
        versoes = _por_patch(fontes.versoes())
        alvos = range(min(escolhas.todos, len(versoes) - 1))
        if escolhas.patch:
            alvos = [i for i, v in enumerate(versoes[:-1]) if v.startswith(f"{escolhas.patch}.")]
            if not alvos:
                log.error("O patch %s não existe no Data Dragon.", escolhas.patch)
                return 2
        listas = []
        for indice in reversed(alvos):
            depois, antes = (fontes.patch(versoes[i]) for i in (indice, indice + 1))
            arquivo = escolhas.saida / f"formato-{FORMATO}" / f"{depois.numero}.json"
            feito = _ler(arquivo)
            try:
                origem = {
                    "jogo": depois.montagem,
                    "anterior": antes.montagem,
                    "receita": _receita(),
                }
                if feito.get("origem") == origem:
                    log.info("O %s já está feito.", depois.numero)
                    continue
                conteudo, avisos = gerar(antes, depois, manual)
            except SemArquivo as falta:
                # O Data Dragon costuma sair antes: amanhã tenta de novo.
                log.info("O %s ainda não está completo: %s", depois.numero, falta)
                continue
            conteudo["desde"] = feito.get("desde", conteudo["desde"])
            _gravar(arquivo, conteudo)
            log.info(
                "%s: %d campeões e %d itens mudaram.",
                depois.numero,
                *(len(conteudo["mudancas"][tipo]) for tipo in ("campeoes", "itens")),
            )
            if avisos:
                listas.append(f"## Patch {depois.numero}\n\n" + "\n".join(f"- {a}" for a in avisos))
        if escolhas.avisos and listas:
            escolhas.avisos.write_text("\n\n".join(listas) + "\n", "utf8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
