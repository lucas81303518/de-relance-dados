"""O que mudou em cada campeão: atributos e habilidades."""

import json
import re

from .fatos import Comparador, Fato, trocou
from .formulas import Fonte, SemConta, _numero
from .textos import (
    GERAIS,
    MELHOR_MAIS,
    MELHOR_MENOS,
    NAO_SEI,
    OUTRO_MODO,
    Mostra,
    Rotulo,
    inteiro,
    mostras,
    rotulo_pelo_nome,
)

LETRAS = "QWER"
POSTOS = {"": 1, "Q": 5, "W": 5, "E": 5, "R": 3}

# Campo da ficha -> nome, multiplicador, sentido. Regeneração vem por segundo; o jogo mostra por 5.
_ATRIBUTOS = (
    ("baseHPModifiable", "Vida inicial", 1, 1),
    ("hpPerLevelModifiable", "Vida por nível", 1, 1),
    ("baseStaticHPRegenModifiable", "Regeneração de Vida", 5, 1),
    ("hpRegenPerLevelModifiable", "Regeneração de Vida por nível", 5, 1),
    ("baseDamageModifiable", "Dano de Ataque inicial", 1, 1),
    ("damagePerLevelModifiable", "Dano de Ataque por nível", 1, 1),
    ("baseArmorModifiable", "Armadura inicial", 1, 1),
    ("armorPerLevelModifiable", "Armadura por nível", 1, 1),
    ("baseMR", "Resistência Mágica inicial", 1, 1),
    ("mrPerLevel", "Resistência Mágica por nível", 1, 1),
    ("baseMoveSpeedModifiable", "Velocidade de Movimento", 1, 1),
    ("attackRangeModifiable", "Alcance do ataque", 1, 1),
    ("attackSpeedModifiable", "Velocidade de Ataque inicial", 1, 1),
    ("attackSpeedRatioModifiable", "Aproveitamento da Velocidade de Ataque", 1, 1),
    ("attackSpeedPerLevelModifiable", "Velocidade de Ataque por nível", 1, 1),
)
_RECURSO = (
    ("{726ee5cd}", "{} inicial", 1),
    ("{6216bf7b}", "{} por nível", 1),
    ("{c4ab3550}", "Regeneração de {}", 5),
    ("{3a509002}", "Regeneração de {} por nível", 5),
)
_PERCENTUAIS = frozenset({"attackSpeedPerLevelModifiable"})
# Nomes da lista "ao subir de posto" que ficam melhores de outro jeito em uma frase.
_TROCAS = (
    (r"^quantidade do escudo$|^resistência do escudo$|^escudo base$", "Escudo"),
    (r"^dano base$|^dano mágico$|^dano físico$|^dano \(ativo\)$", "Dano"),
    (r"^cura base$", "Cura"),
    (r"^(?:redução (?:de|na) velocidade(?: de movimento)?)$", "Lentidão"),
    (r"^dano em monstro$|^dano de monstro adicional$", "Dano em monstros"),
)
# Rótulos que só dizem "quanto do atributo entra na conta": o texto da habilidade diz melhor.
_GENERICOS = re.compile(
    r"multiplicador|pdh|dda|percentual|porcentagem|%|por vida|custo|recarga|\|", re.IGNORECASE
)


def ficha(arquivo: dict) -> dict | None:
    """O registro com os atributos e a lista de habilidades do campeão."""
    for caminho, objeto in arquivo.items():
        if caminho.lower().endswith("/characterrecords/root") and isinstance(objeto, dict):
            return objeto
    return None


def _curto(caminho: str) -> str:
    return caminho.split("/")[-1].lower()


class Habilidade:
    def __init__(self, magia: dict, irmas: dict):
        self.magia = magia
        self.fonte = Fonte(
            magia.get("DataValues"),
            magia.get("mSpellCalculations"),
            magia.get("mEffectAmount"),
            irmas,
        )
        dica = (magia.get("mClientData") or {}).get("mTooltipData") or {}
        self.chaves = dica.get("mLocKeys") or {}
        self.lista = ((dica.get("mLists") or {}).get("LevelUp") or {}).get("Elements") or ()
        self.niveis = ((dica.get("mLists") or {}).get("LevelUp") or {}).get("levelCount")

    def texto(self, textos: dict) -> str:
        chaves = ("keyTooltip", "keyTooltipExtended", "keyTooltipExtendedBelowLine")
        achados = []
        for chave in chaves:
            um = inteiro(textos, self.chaves.get(chave))
            if um and um not in achados:
                achados.append(um)
        return "<br>".join(achados)

    def ao_subir(self, textos: dict) -> dict[str, tuple[Rotulo, Mostra]]:
        """{nome do número: rótulo}, da lista do que melhora a cada posto."""
        achados = {}
        for um in self.lista:
            nome = (um.get("type") or "").replace("%d", str(um.get("typeIndex") or 1))
            rotulo = (textos.get((um.get("nameOverride") or "").lower()) or "").strip(" :")
            if not nome or not rotulo or nome.lower() in GERAIS or "@" in rotulo:
                continue
            for padrao, melhor in _TROCAS:
                if re.search(padrao, rotulo, re.IGNORECASE):
                    rotulo = melhor
            unidade = "%" if um.get("Style") == 1 else ""
            if not unidade and re.search(r"duração|recarga", rotulo, re.IGNORECASE):
                unidade = "s"
            mostra = Mostra(nome, float(um.get("multiplier") or 1), unidade, None)
            achados.setdefault(nome.lower(), (Rotulo(rotulo), mostra))
        return achados

    def gerais(self, postos: int) -> dict[str, tuple[str, list, int, str]]:
        """Recarga, custo, recarga de carga e alcance: {campo: (nome, valores, sentido, unid)}."""
        magia = self.magia

        def valores(*campos, inicio):
            for campo in campos:
                bruto = magia.get(campo)
                if isinstance(bruto, dict):
                    bruto = bruto.get("values")
                if bruto:
                    lista = [_numero(valor) for valor in bruto]
                    return [lista[min(inicio + p, len(lista) - 1)] for p in range(postos)]
            return [0.0] * postos

        return {
            "recarga": (
                "Recarga", valores("Cooldown", "cooldownTime", inicio=1), MELHOR_MENOS, "s",
            ),
            "carga": (
                "Recarga de cada carga", valores("mAmmoRechargeTime", inicio=1), MELHOR_MENOS, "s",
            ),
            "custo": ("Custo", valores("manaValues", "mana", inicio=0), MELHOR_MENOS, ""),
            "alcance": (
                "Alcance",
                valores("castRangeDisplayOverride", "castRange", inicio=1),
                MELHOR_MAIS,
                "",
            ),
        }  # fmt: skip


class Campeao:
    def __init__(self, arquivo: dict):
        self.ficha = ficha(arquivo) or {}
        self.habilidades: dict[str, Habilidade] = {}
        fontes = {}
        for caminho, objeto in arquivo.items():
            if isinstance(objeto, dict) and isinstance(objeto.get("mSpell"), dict):
                habilidade = Habilidade(objeto["mSpell"], fontes)
                self.habilidades[_curto(caminho)] = habilidade
                fontes[_curto(caminho)] = habilidade.fonte
        self.letras = self._letras(arquivo)

    def _letras(self, arquivo: dict) -> dict[str, list[str]]:
        """{letra: habilidades}, com a passiva em "" e a principal de cada letra primeiro."""
        principais = [_curto(c) for c in self.ficha.get("spells") or ()][:4]
        por_letra = dict(zip(LETRAS, principais, strict=False))
        por_letra[""] = _curto(self.ficha.get("mCharacterPassiveSpell") or "")
        grupos = [
            [_curto(filha) for filha in objeto.get("mChildSpells") or ()]
            for objeto in arquivo.values()
            if isinstance(objeto, dict) and objeto.get("__type") == "AbilityObject"
        ]
        letras, donas = {}, {}
        for letra in ("", *LETRAS):
            principal = por_letra.get(letra, "")
            letras[letra] = [principal] if principal in self.habilidades else []
            donas[principal] = letra
        for grupo in grupos:
            letra = next((donas[nome] for nome in grupo if nome in donas), None)
            if letra is None:
                # Segunda forma (Elise, Jayce, Nidalee): a letra está no nome da habilidade.
                achado = re.search(r"([qwer])(?:ability|cast|\d)*$", grupo[0] if grupo else "")
                letra = achado[1].upper() if achado else None
            if letra is None:
                continue
            for nome in grupo:
                if nome in self.habilidades and nome not in letras[letra]:
                    letras[letra].append(nome)
        return letras

    def letra_de(self, habilidade: str) -> str | None:
        return next((letra for letra, nomes in self.letras.items() if habilidade in nomes), None)

    def atributos(self) -> list[tuple[str, float, int, str]]:
        lista = []
        for campo, nome, vezes, sentido in _ATRIBUTOS:
            unidade = "%" if campo in _PERCENTUAIS else ""
            lista.append((nome, _numero(self.ficha.get(campo)) * vezes, sentido, unidade))
        recurso = self.ficha.get("primaryAbilityResource") or {}
        tipo = recurso.get("arType") or 0
        # Só Mana e Energia: os outros recursos (Fúria, Coragem) não crescem desse jeito.
        if tipo in (0, 1):
            for campo, nome, vezes in _RECURSO:
                valor = _numero(recurso.get(campo)) * vezes
                lista.append((nome.format("Energia" if tipo else "Mana"), valor, 1, ""))
        return lista


_RECURSOS = {0: "mana", 1: "energia"}  # o resto (Fúria, Coragem, nenhum) não tem custo a contar
_CAMPOS_DO_RECURSO = ("inicial", "por_nivel", "regeneracao", "regeneracao_por_nivel")


def _valor(numero: float) -> int | float:
    """Como o jogo mostra: até duas casas, e inteiro quando é inteiro."""
    arredondado = round(numero, 2)
    return int(arredondado) if arredondado == int(arredondado) else arredondado


def _por_posto(valores: list[float]) -> list[int | float]:
    """Um número só quando é o mesmo em todos os postos: o arquivo fica menor."""
    lista = [_valor(valor) for valor in valores]
    return lista[:1] if len(set(lista)) == 1 else lista


def numeros(arquivo: dict) -> dict:
    """Para a seleção (como usar as habilidades): o recurso do campeão e, de Q, W, E e R, o custo
    e a recarga de cada posto. A regeneração vem por 5 segundos, como o jogo mostra."""
    campeao = Campeao(arquivo)
    recurso = campeao.ficha.get("primaryAbilityResource") or {}
    tipo = _RECURSOS.get(recurso.get("arType") or 0, "outro")
    if not _numero(recurso.get(_RECURSO[0][0])):
        tipo = "outro"  # sem nada a gastar (Garen): o arquivo do jogo diz "mana" com zero
    saida: dict = {"recurso": tipo}
    if tipo != "outro":
        for nome, (campo, _, vezes) in zip(_CAMPOS_DO_RECURSO, _RECURSO, strict=True):
            saida[nome] = _valor(_numero(recurso.get(campo)) * vezes)
    for letra in LETRAS:
        nomes = campeao.letras.get(letra) or ()
        if not nomes:
            continue
        habilidade = campeao.habilidades[nomes[0]]
        gerais = habilidade.gerais(habilidade.niveis or POSTOS[letra])
        parte = {"recarga": _por_posto(gerais["recarga"][1])}
        if tipo != "outro" and any(gerais["custo"][1]):
            parte["custo"] = _por_posto(gerais["custo"][1])
        saida[letra] = parte
    if tipo != "outro" and not any("custo" in saida.get(letra, {}) for letra in LETRAS):
        # Mana na ficha e nenhuma habilidade que a gaste (Viego): na seleção, não há o que contar.
        return {"recurso": "outro", **{letra: saida[letra] for letra in LETRAS if letra in saida}}
    return saida


# Para o painel de particularidades da seleção: {campo da ficha: nome no arquivo do patch}.
_DA_FICHA = {
    "attackRangeModifiable": "alcance",
    "baseMoveSpeedModifiable": "velocidade",
    "baseHPModifiable": "vida",
    "baseArmorModifiable": "armadura",
    "baseMR": "resistencia",
}


def atributos(arquivo: dict) -> dict[str, int]:
    """O alcance do ataque, a velocidade, a vida, a armadura e a resistência mágica no nível 1."""
    dados = Campeao(arquivo).ficha
    return {nome: round(_numero(dados.get(campo))) for campo, nome in _DA_FICHA.items()}


def _onde(letra: str) -> str:
    return f"do {letra}" if letra else "da passiva"


def _assinatura(conta) -> str:
    return json.dumps(conta, sort_keys=True)


class _Troca:
    """A comparação de um campeão entre dois patches."""

    def __init__(self, antes: Campeao, depois: Campeao, textos_antes: dict, textos: dict):
        self.antes, self.depois = antes, depois
        self.textos_antes, self.textos = textos_antes, textos
        self.fatos: list[Fato] = []
        self.avisos: list[str] = []
        self.explicados: set[tuple[str, str]] = set()
        self.sem_nome: list[tuple[str, set]] = []

    def fazer(self) -> tuple[list[Fato], list[str]]:
        self._atributos()
        for letra in ("", *LETRAS):
            postos = self._postos(letra)
            for nome in self.depois.letras.get(letra, ()):
                self._gerais(letra, nome, postos)
        # Primeiro o que cada habilidade diz de si; depois o que ela cita das outras.
        for citadas in (False, True):
            for letra in ("", *LETRAS):
                for nome in self.depois.letras.get(letra, ()):
                    self._textos(letra, nome, citadas)
        # O que aparece no texto, mudou e ficou sem explicação não pode sumir em silêncio.
        for letra, mudaram in self.sem_nome:
            if mudaram - self.explicados:
                onde = f"no {letra}" if letra else "na passiva"
                self._juntar(Fato(f"Outras mudanças {onde}", NAO_SEI))
        self._sem_texto()
        return self.fatos, self.avisos

    def _postos(self, letra: str) -> int:
        nomes = self.depois.letras.get(letra) or ()
        if letra and nomes and (niveis := self.depois.habilidades[nomes[0]].niveis):
            return niveis
        return POSTOS[letra]

    def _atributos(self) -> None:
        antigos = {nome: valor for nome, valor, *_ in self.antes.atributos()}
        for nome, valor, sentido, unidade in self.depois.atributos():
            if nome in antigos and (
                fato := trocou(nome, [antigos[nome]], [valor], sentido, unidade)
            ):
                self.fatos.append(fato)

    def _gerais(self, letra: str, nome: str, postos: int) -> None:
        velha, nova = self.antes.habilidades.get(nome), self.depois.habilidades[nome]
        # As de apoio repetem números que o jogo não mostra: vale a principal de cada forma.
        if velha is None or not nova.chaves.get("keyTooltip") or not letra:
            return
        antigos = velha.gerais(postos)
        for campo, (rotulo, valores, sentido, unidade) in nova.gerais(postos).items():
            velhos = antigos[campo][1]
            if not any(velhos) or not any(valores):
                if any(velhos) != any(valores):
                    self.avisos.append(
                        f"{_onde(letra)} ({nome}): {rotulo} {velhos} -> {valores}, só de um lado"
                    )
                continue
            if campo == "alcance" and max(velhos + valores) >= 5000:
                continue  # "alcance do mapa todo" é só um jeito de escrever
            if fato := trocou(f"{rotulo} {_onde(letra)}", velhos, valores, sentido, unidade):
                self._juntar(fato)

    def _juntar(self, fato: Fato) -> None:
        """O jogo repete o mesmo número em vários textos: basta dizer uma vez."""

        def resumo(um: Fato) -> tuple:
            titulo, _, numeros = um.texto.partition(": ")
            return titulo.rsplit(" d", 1)[-1], numeros or titulo, um.sentido

        if all(resumo(fato) != resumo(outro) for outro in self.fatos):
            self.fatos.append(fato)

    def _outro(self, fatos: list[Fato]) -> list[Fato]:
        """Dois danos diferentes da mesma habilidade não podem parecer a mesma linha."""
        titulos = {fato.texto.partition(":")[0] for fato in self.fatos}

        def distinguir(fato: Fato) -> Fato:
            titulo, _, resto = fato.texto.partition(":")
            if titulo not in titulos:
                return fato
            if titulo.startswith("Dano"):
                return Fato(f"Outro {titulo[0].lower()}{titulo[1:]}:{resto}", fato.sentido)
            return Fato(f"{titulo} (outro valor):{resto}", fato.sentido)

        return [distinguir(fato) for fato in fatos]

    def _textos(self, letra: str, nome: str, citadas: bool) -> None:
        nova, velha = self.depois.habilidades[nome], self.antes.habilidades.get(nome)
        ao_subir = nova.ao_subir(self.textos)
        do_texto = mostras(nova.texto(self.textos))
        velhas = mostras(velha.texto(self.textos_antes)) if velha else []
        citados = {mostra.nome.lower() for mostra in do_texto}
        da_lista = [mostra for chave, (_, mostra) in ao_subir.items() if chave not in citados]
        trocas = self._trocas_de_nome(nome, do_texto, velhas)
        for mostra in (*do_texto, *da_lista):
            dona = mostra.habilidade or nome
            if (dona != nome) != citadas or mostra.nome.lower() in GERAIS:
                continue
            onde = self.depois.letra_de(dona)
            onde = letra if onde is None else onde
            par = [c.habilidades.get(dona) for c in (self.antes, self.depois)]
            if None in par or not par[1].fonte.tem(mostra.nome):
                continue
            comparador = Comparador(par[0].fonte, par[1].fonte, self._postos(onde))
            nome_antes = self._nome_antes(mostra, comparador, velhas, trocas)
            if nome_antes is None:
                self.avisos.append(f"{_onde(letra)} ({dona}): {mostra.nome} é novo no texto")
                oficial = ao_subir.get(mostra.nome.lower())
                if oficial is None or not _GENERICOS.search(oficial[0].nome):
                    self.sem_nome.append((onde, {("novo", dona)}))
                continue
            antiga = next((um for um in velhas if um.nome.lower() == nome_antes.lower()), mostra)
            self._comparar(onde, dona, antiga, nome_antes, mostra, comparador, ao_subir)

    def _trocas_de_nome(self, nome: str, novas: list, velhas: list) -> dict[str, str]:
        """{nome novo: nome antigo}, quando o texto é o mesmo e só os nomes mudaram.

        Um número fora do lugar já mostra que a habilidade foi refeita, e aí nada se compara.
        """
        if not velhas or len(novas) != len(velhas):
            return {}
        velha = self.antes.habilidades[nome].fonte
        trocas = {}
        for um, outro in zip(novas, velhas, strict=True):
            if um.rotulo != outro.rotulo or um.unidade != outro.unidade:
                return {}
            if not um.habilidade and not velha.tem(um.nome):
                trocas[um.nome.lower()] = outro.nome
        return trocas

    @staticmethod
    def _nome_antes(mostra, comparador, velhas, trocas) -> str | None:
        """Com que nome este número estava no patch de antes."""
        nome, antes, depois = mostra.nome, comparador.antes, comparador.depois
        if antes.tem(nome) and antes.e_conta(nome) == depois.e_conta(nome):
            return nome
        if antes.tem(nome) and depois.e_conta(nome):
            # O nome era só a parte fixa e agora é a conta toda: vale a conta que o usava.
            contas = [um.nome for um in velhas if antes.e_conta(um.nome)] or list(antes.calculos)
            contas = [conta for conta in contas if nome.lower() in antes.usados(conta)]
            return min(contas, key=lambda conta: len(antes.usados(conta)), default=nome)
        sumiram = [um for um in (*antes.calculos, *antes.dados) if not depois.tem(um)]
        igual = next((um for um in sumiram if comparador.igual(um, mostra)), None)
        outro = igual or trocas.get(nome.lower())
        return outro if outro and antes.tem(outro) else None

    def _comparar(self, letra, dona, antiga, nome_antes, mostra, comparador, ao_subir) -> None:
        mudaram = comparador.mudou_em(nome_antes, mostra.nome)
        contas = (comparador.antes.conta(nome_antes), comparador.depois.conta(mostra.nome))
        if _assinatura(contas[0]) != _assinatura(contas[1]):
            mudaram = mudaram | {f"conta:{mostra.nome.lower()}"}
        novos = {(dona, um) for um in mudaram if not OUTRO_MODO.search(um)} - self.explicados
        if not novos:
            return
        rotulo = self._rotulo(mostra, comparador, ao_subir)
        try:
            fatos, sobrou = comparador.comparar(
                nome_antes, antiga.fator, mostra, rotulo, _onde(letra)
            )
        except SemConta as erro:
            self.avisos.append(f"{_onde(letra)} ({dona}): {mostra.nome}: {erro}")
            return
        if sobrou:
            self.avisos.append(f"{_onde(letra)} ({dona}): {mostra.nome}: {sobrou}")
            # Com uma parte explicada, a outra ainda precisa aparecer.
            self.sem_nome.append((letra, {("sobrou", dona, mostra.nome)} if fatos else novos))
        for fato in self._outro(fatos):
            self._juntar(fato)
        if fatos:
            self.explicados |= novos

    def _rotulo(self, mostra: Mostra, comparador: Comparador, ao_subir: dict) -> Rotulo | None:
        """O nome da lista de postos, se for claro; senão, o que o texto em volta diz."""
        usados = {mostra.nome.lower()} | comparador.depois.usados(mostra.nome)
        oficial = [ao_subir[um][0] for um in sorted(usados) if um in ao_subir]
        oficial = [um for um in oficial if not _GENERICOS.search(um.nome)]
        do_texto = mostra.rotulo
        if len(oficial) != 1:
            return do_texto or rotulo_pelo_nome(mostra.nome)
        nome = oficial[0].nome
        if do_texto is None:
            achado = rotulo_pelo_nome(nome)
            sentido = NAO_SEI if achado is None else achado.sentido
            return Rotulo(nome, sentido)
        return Rotulo(nome, do_texto.sentido, do_texto.de_que)

    def _sem_texto(self) -> None:
        """Números que mudaram e nenhum texto mostra: quem revisa decide se importam."""
        for nome, nova in self.depois.habilidades.items():
            velha = self.antes.habilidades.get(nome)
            if velha is None:
                self.avisos.append(f"habilidade nova nos arquivos: {nome}")
                continue
            for dado in velha.fonte.dados.keys() & nova.fonte.dados.keys():
                antes, depois = velha.fonte.dados[dado][1:], nova.fonte.dados[dado][1:]
                if antes == depois or OUTRO_MODO.search(dado):
                    continue
                if (nome, dado) not in self.explicados:
                    self.avisos.append(
                        f"{nome}: {dado} {antes[:5]} -> {depois[:5]}, que nenhum texto mostra"
                    )


def comparar(
    antes: dict, depois: dict, textos_antes: dict, textos: dict
) -> tuple[list[Fato], list[str]]:
    """O que mudou em um campeão, e o que ficou sem explicação."""
    return _Troca(Campeao(antes), Campeao(depois), textos_antes, textos).fazer()
