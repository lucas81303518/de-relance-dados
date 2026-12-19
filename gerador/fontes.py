"""Baixa, uma vez só, os arquivos públicos de cada patch.

Data Dragon é o oficial da Riot: diz quais patches existem e o que está na loja. CommunityDragon
traz os arquivos do próprio jogo, onde estão os números das habilidades.
"""

import gzip
import json
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from functools import cached_property
from pathlib import Path

from .formulas import arrumar

_DD = "https://ddragon.leagueoflegends.com"
_CD = "https://raw.communitydragon.org"
# Um nome qualquer, mas honesto: sem ele, o CommunityDragon recusa o pedido.
_CABECALHOS = {"User-Agent": "dados-do-patch/1", "Accept-Encoding": "gzip"}
_PAUSA = 0.1
_TENTATIVAS = 4
_MAIOR = 200 * 1024 * 1024


class SemArquivo(Exception):
    """O servidor não tem este arquivo (ainda)."""


def baixar(url: str) -> tuple[bytes, str]:
    """O conteúdo e quando o servidor diz que ele mudou."""
    for tentativa in range(_TENTATIVAS):
        try:
            pedido = urllib.request.Request(url, headers=_CABECALHOS)
            with urllib.request.urlopen(pedido, timeout=90) as resposta:
                corpo = resposta.read(_MAIOR)
                if resposta.headers.get("Content-Encoding") == "gzip":
                    corpo = gzip.decompress(corpo)
                time.sleep(_PAUSA)
                return corpo, resposta.headers.get("Last-Modified") or ""
        except urllib.error.HTTPError as erro:
            if erro.code == 404:
                raise SemArquivo(url) from None
            falha = erro
        except OSError as erro:
            falha = erro
        time.sleep(2**tentativa)
    raise falha


class Fontes:
    """`pasta` guarda o que já foi baixado, para não repetir pedidos."""

    def __init__(self, pasta: Path):
        self._pasta = pasta

    def versoes(self) -> list[str]:
        """As versões do Data Dragon, da mais nova para a mais antiga: "16.24.1"."""
        corpo, _ = baixar(f"{_DD}/api/versions.json")
        return [v for v in json.loads(corpo) if v[:1].isdigit()]

    def patch(self, versao: str) -> "Patch":
        return Patch(self, versao)

    def ler(self, guardado: str, url: str, arrumar=None):
        arquivo = self._pasta / guardado
        if not arquivo.exists():
            corpo, quando = baixar(url)
            json.loads(corpo)  # arquivo pela metade não fica guardado
            arquivo.parent.mkdir(parents=True, exist_ok=True)
            arquivo.write_bytes(corpo)
            if quando:
                (arquivo.parent / f"{arquivo.name}.quando").write_text(quando, "utf8")
        return json.loads(arquivo.read_bytes(), object_hook=arrumar)

    def quando(self, guardado: str) -> str:
        """O dia em que o servidor publicou o arquivo: "2026-12-08"."""
        arquivo = self._pasta / f"{guardado}.quando"
        if not arquivo.exists():
            return datetime.now(UTC).date().isoformat()
        return parsedate_to_datetime(arquivo.read_text("utf8")).date().isoformat()


class Patch:
    def __init__(self, fontes: Fontes, versao: str):
        self._fontes = fontes
        self.versao = versao
        self.numero = ".".join(versao.split(".")[:2])

    def _cd(self, nome: str, caminho: str, arrumar=None):
        url = f"{_CD}/{self.numero}/{caminho}"
        return self._fontes.ler(f"cd/{self.numero}/{nome}", url, arrumar)

    @cached_property
    def montagem(self) -> str:
        """A versão exata dos arquivos do jogo: muda quando a Riot corrige algo no meio."""
        return self._cd("content-metadata.json", "content-metadata.json")["version"]

    @cached_property
    def itens(self) -> dict[str, dict]:
        url = f"{_DD}/cdn/{self.versao}/data/pt_BR/item.json"
        return self._fontes.ler(f"dd/{self.numero}/item.json", url)["data"]

    @property
    def desde(self) -> str:
        _ = self.itens
        return self._fontes.quando(f"dd/{self.numero}/item.json")

    @cached_property
    def itens_do_jogo(self) -> dict[str, dict]:
        return self._cd("items.bin.json", "game/items.cdtb.bin.json", arrumar)

    @cached_property
    def textos(self) -> dict[str, str]:
        caminho = "game/pt_br/data/menu/en_us/lol.stringtable.json"
        return self._cd("textos.json", caminho)["entries"]

    @cached_property
    def campeoes(self) -> dict[int, dict]:
        """{id: {name, alias}}. De 1000 em diante são versões de outros modos."""
        lista = self._do_client("champion-summary.json", "pt_br", "champion-summary.json")
        return {c["id"]: c for c in lista if 0 < c["id"] < 1000}

    @cached_property
    def nomes_em_ingles(self) -> dict[int, str]:
        lista = self._do_client("champion-summary-en.json", "default", "champion-summary.json")
        return {c["id"]: c["name"] for c in lista if 0 < c["id"] < 1000}

    @cached_property
    def runas(self) -> dict[int, dict]:
        return {r["id"]: r for r in self._do_client("perks.json", "pt_br", "perks.json")}

    @cached_property
    def angulares(self) -> list[int]:
        """As pedras angulares, na ordem das trilhas: a primeira fileira de cada uma."""
        estilos = self._do_client("perkstyles.json", "pt_br", "perkstyles.json")["styles"]
        return [
            runa
            for estilo in estilos
            for fileira in estilo.get("slots") or ()
            if fileira.get("type") == "kKeyStone"
            for runa in fileira.get("perks") or ()
        ]

    def _do_client(self, guardado: str, idioma: str, nome: str):
        pasta = "plugins/rcp-be-lol-game-data/global"
        return self._cd(guardado, f"{pasta}/{idioma}/v1/{nome}")

    def campeao(self, apelido: str) -> dict:
        """O arquivo do jogo com os atributos e as habilidades."""
        nome = apelido.lower()
        caminho = f"game/data/characters/{nome}/{nome}.bin.json"
        return self._cd(f"camp/{nome}.json", caminho, arrumar)
