"""Transforma a diferença entre dois números em uma frase curta em português."""

import re
from dataclasses import dataclass

from .formulas import FIXO, NIVEIS, Fonte, SemConta
from .textos import MELHOR_MAIS, MELHOR_MENOS, NAO_SEI, Mostra, Rotulo

FORTALECIDO, ENFRAQUECIDO, AJUSTADO, NOVO = "fortalecido", "enfraquecido", "ajustado", "novo"

# De onde vem cada parte de uma conta, como o jogo escreve em português.
_PARTES = {
    "ap": "do Poder de Habilidade",
    "ad": "do Dano de Ataque",
    "ad_base": "do Dano de Ataque base",
    "ad_adicional": "do Dano de Ataque adicional",
    "armadura": "da sua Armadura",
    "armadura_adicional": "da sua Armadura adicional",
    "resistencia": "da sua Resistência Mágica",
    "resistencia_adicional": "da sua Resistência Mágica adicional",
    "vida": "da sua Vida máxima",
    "vida_base": "da sua Vida base",
    "vida_adicional": "da sua Vida adicional",
    "mana": "do seu Mana máximo",
    "mana_adicional": "do seu Mana adicional",
    "velocidade_de_ataque_adicional": "da Velocidade de Ataque adicional",
    "letalidade": "da sua Letalidade",
    "critico": "da Chance de Acerto Crítico",
}


@dataclass(frozen=True)
class Fato:
    texto: str
    sentido: int  # 1 melhora, -1 piora, 0 não dá para dizer


_SEM_FIM = 1000  # segundos: o jogo escreve "até a partida acabar" como um tempo enorme
# O jogo guarda estes como fração: 11 por ponto quer dizer 11% do que aparece na tela.
_FRACOES = re.compile(r"velocidade_de_ataque|critico")


def numero(valor: float) -> str:
    if abs(valor) >= 5 and abs(valor - round(valor)) < 0.02:
        valor = round(valor)  # 15 vezes 0,667 é 10, e não 10,01
    casas = 2 if abs(valor) >= 0.1 else 3
    texto = f"{valor:.{casas}f}".rstrip("0").rstrip(".")
    return "0" if texto in ("", "-0") else texto.replace(".", ",")


def serie(valores: list[float], unidade: str = "") -> str:
    """ "40/55/70", ou só "40" quando não muda com o posto."""
    if unidade == "s" and min(valores) >= _SEM_FIM:
        return "sem limite"
    textos = [numero(valor) for valor in valores]
    if len(set(textos)) == 1:
        textos = textos[:1]
    return "/".join(textos) + ("%" if unidade == "%" else f" {unidade}" if unidade else "")


def direcao(antes: list[float], depois: list[float], sentido: int) -> int:
    """Se a troca é boa para quem usa. Melhora aqui e piora ali não é nem uma nem outra."""
    diferencas = [d - a for a, d in zip(antes, depois, strict=True) if abs(d - a) > 1e-6]
    if all(d > 0 for d in diferencas):
        return sentido
    if all(d < 0 for d in diferencas):
        return -sentido
    return NAO_SEI


def iguais(antes: list[float], depois: list[float]) -> bool:
    return all(abs(a - d) <= 1e-4 * max(1.0, abs(a)) for a, d in zip(antes, depois, strict=True))


def _sem_quebrados(*lados: list[float]) -> list[list[float]]:
    """O jogo mostra dano sem casas. Só arredonda se a diferença continuar aparecendo."""
    inteiros = [[float(int(abs(v) + 0.5)) * (1 if v >= 0 else -1) for v in lado] for lado in lados]
    grandes = min(abs(v) for lado in lados for v in lado) >= 20
    mudou_igual = [a != d for a, d in zip(*lados, strict=True)]
    continua = [a != d for a, d in zip(*inteiros, strict=True)]
    return inteiros if grandes and mudou_igual == continua else list(lados)


def trocou(nome: str, antes: list, depois: list, sentido: int, unidade: str = "") -> Fato | None:
    """ "Recarga do R: 130/110/90 s para 130/120/110 s"."""
    if iguais(antes, depois):
        return None
    frase = f"{nome}: {serie(antes, unidade)} para {serie(depois, unidade)}"
    return Fato(frase, direcao(antes, depois, sentido))


def sentido_geral(fatos: list[Fato]) -> str:
    sentidos = {fato.sentido for fato in fatos}
    if sentidos == {MELHOR_MAIS}:
        return FORTALECIDO
    if sentidos == {MELHOR_MENOS}:
        return ENFRAQUECIDO
    return AJUSTADO


def pelo_posto(valores: list[float]) -> int:
    """Subir de posto só melhora: se o número cresce com ele, mais é melhor."""
    if valores[-1] > valores[0] + 1e-6:
        return MELHOR_MAIS
    if valores[-1] < valores[0] - 1e-6:
        return MELHOR_MENOS
    return NAO_SEI


class Comparador:
    """Compara um número do texto nos dois patches, em todos os postos e níveis."""

    def __init__(self, antes: Fonte, depois: Fonte, postos: int):
        self.antes, self.depois, self.postos = antes, depois, postos

    def _grade(self, fonte: Fonte, nome: str, fator: float) -> dict:
        """{de onde vem: {(posto, nível): quanto}}."""
        fator *= 100 if fonte.em_porcentagem(nome) else 1
        grade = {}
        for posto in range(1, self.postos + 1):
            for nivel in (1, 9, NIVEIS):
                for de, quanto in fonte.valor(nome, posto, nivel).items():
                    grade.setdefault(de, {})[posto, nivel] = quanto * fator
        return grade

    def igual(self, nome_antes: str, mostra: Mostra) -> bool:
        """Se os dois nomes dão o mesmo número: a Riot só trocou o nome dele."""
        try:
            antes = self._grade(self.antes, nome_antes, 1)
            depois = self._grade(self.depois, mostra.nome, 1)
        except SemConta:
            return False
        return (
            bool(depois)
            and antes.keys() == depois.keys()
            and all(
                iguais(list(antes[de].values()), list(depois[de].values()))
                for de in depois
                if antes[de].keys() == depois[de].keys()
            )
        )

    def mudou_em(self, nome_antes: str, nome: str) -> set[str]:
        """Quais valores por trás deste número mudaram. Vazio: só a forma da conta mudou."""
        usados = self.antes.usados(nome_antes) | self.depois.usados(nome)
        mudaram = set()
        for usado in usados:
            for posto in range(1, self.postos + 1):
                try:
                    if self.antes.valor(usado, posto) != self.depois.valor(usado, posto):
                        mudaram.add(usado)
                        break
                except SemConta:
                    mudaram.add(usado)
                    break
        return mudaram

    def comparar(
        self, nome_antes: str, fator: float, mostra: Mostra, rotulo: Rotulo | None, onde: str
    ) -> tuple[list[Fato], str]:
        """As frases desta mudança e o que ficou sem frase. `SemConta` se nem deu para calcular.

        `fator` é o do texto de antes: 50 e 0,5 podem ser os mesmos 50%.
        """
        grades = (
            self._grade(self.antes, nome_antes, fator),
            self._grade(self.depois, mostra.nome, mostra.fator),
        )
        unidade = "%" if self.depois.em_porcentagem(mostra.nome) else mostra.unidade
        fatos, sobrou = [], ""
        # O dano crítico nunca é zero: sem ele, o resto da mesma conta não diz nada sozinho.
        presos = {
            "*".join(p for p in de.split("*") if p != "dano_critico")
            for de in grades[0].keys() | grades[1].keys()
            if "dano_critico" in de.split("*")
        }
        for de in sorted(grades[0].keys() | grades[1].keys(), key=lambda d: (d != FIXO, d)):
            antes, depois = (self._serie(grade.get(de, {})) for grade in grades)
            if iguais(antes[0], depois[0]) and iguais(antes[1], depois[1]):
                continue
            if de != FIXO and self._so_acompanha(de, grades):
                continue
            if rotulo is None:
                sobrou = "mudou, mas o texto não diz o que é"
            elif de in presos:
                sobrou = "conta com dano_critico"
            elif de == FIXO:
                fatos.append(self._fato_fixo(antes, depois, unidade, rotulo, onde))
            elif de != "acumulo" and de not in _PARTES:
                sobrou = f"conta com {de}"
            else:
                fatos.append(self._fato_de_parte(de, antes, depois, unidade, rotulo, onde))
        return fatos, sobrou

    @staticmethod
    def _so_acompanha(de: str, grades: tuple) -> bool:
        """Uma parte que é sempre a mesma fatia da fixa: mudou só porque a fixa mudou."""
        fatias = []
        for grade in grades:
            fixa, parte = grade.get(FIXO), grade.get(de)
            if not fixa or not parte or fixa.keys() != parte.keys():
                return False
            fatias += [parte[onde] / fixa[onde] for onde in fixa]
        return max(fatias) - min(fatias) <= 1e-4 * max(1.0, abs(fatias[0]))

    def _serie(self, valores: dict) -> tuple[list, list]:
        """Os valores por posto, no nível 1, e por nível, no último posto."""
        por_posto = [valores.get((posto, 1), 0.0) for posto in range(1, self.postos + 1)]
        por_nivel = [valores.get((self.postos, nivel), 0.0) for nivel in (1, 9, NIVEIS)]
        return por_posto, por_nivel

    def _fato_fixo(self, antes, depois, unidade, rotulo: Rotulo, onde) -> Fato:
        sentido = rotulo.sentido or self._sentido_do_posto(antes[0], depois[0])
        sinal = -1 if max(antes[0] + depois[0] + antes[1] + depois[1]) <= 0 else 1
        antes, depois = ([[v * sinal for v in s] for s in lado] for lado in (antes, depois))
        de_que = f" {rotulo.de_que}" if rotulo.de_que else ""
        if self._sobe_com_nivel(antes) or self._sobe_com_nivel(depois):
            # Com posto e nível ao mesmo tempo, vale a ponta: o último posto.
            frase = self._pelos_niveis(antes[1], depois[1], unidade)
            return Fato(
                f"{rotulo.nome} {onde}: {frase}{de_que} (do nível 1 ao {NIVEIS})",
                direcao(antes[1], depois[1], sentido),
            )
        sentido = direcao(antes[0], depois[0], sentido)
        um, outro = antes[0], depois[0]
        if unidade == "":
            um, outro = _sem_quebrados(um, outro)
        frase = f"{rotulo.nome} {onde}: {serie(um, unidade)} para {serie(outro, unidade)}"
        return Fato(f"{frase}{de_que}", sentido)

    @staticmethod
    def _pelos_niveis(antes: list, depois: list, unidade: str) -> str:
        """ "de 40 a 140 para 30 a 130"."""
        textos = [
            f"{numero(lado[0])} a {serie(lado[-1:], unidade)}"
            if numero(lado[0]) != numero(lado[-1])
            else serie(lado[:1], unidade)
            for lado in (antes, depois)
        ]
        return f"de {textos[0]} para {textos[1]}"

    def _fato_de_parte(self, de, antes, depois, unidade, rotulo: Rotulo, onde) -> Fato:
        sentido = rotulo.sentido or MELHOR_MAIS
        por = 0 if not iguais(antes[0], depois[0]) else 1
        antes, depois = antes[por], depois[por]
        if de == "acumulo":
            frase = f"{rotulo.nome} {onde}: {serie(antes, unidade)} para {serie(depois, unidade)}"
            return Fato(f"{frase} por acúmulo", direcao(antes, depois, sentido))
        nome, vezes = _PARTES[de], 100
        if _FRACOES.match(de) and unidade != "%":
            vezes = 1
        elif unidade == "%" and not _FRACOES.match(de):
            nome = "a cada 100 " + re.sub(r"^d[oa] ", "de ", nome).replace("de sua", "da sua")
            nome = nome.replace("de seu", "do seu")
        valores = [[valor * vezes for valor in lado] for lado in (antes, depois)]
        if not any(antes):
            frase = f"{rotulo.nome} {onde}: agora soma {serie(valores[1], '%')} {nome}"
            return Fato(frase, sentido)
        if not any(depois):
            frase = f"{rotulo.nome} {onde}: não soma mais {serie(valores[0], '%')} {nome}"
            return Fato(frase, -sentido)
        sentido = direcao(antes, depois, sentido)
        if por:
            frase = self._pelos_niveis(*valores, "%")
            return Fato(f"{rotulo.nome} {onde}: {frase} {nome} (do nível 1 ao {NIVEIS})", sentido)
        frase = f"{rotulo.nome} {onde}: {serie(valores[0], '%')} para {serie(valores[1], '%')}"
        return Fato(f"{frase} {nome}", sentido)

    @staticmethod
    def _sobe_com_nivel(lado) -> bool:
        return len({numero(valor) for valor in lado[1]}) > 1

    @staticmethod
    def _sentido_do_posto(antes, depois) -> int:
        um, outro = pelo_posto(antes), pelo_posto(depois)
        return um if um == outro else um or outro if not (um and outro) else NAO_SEI
