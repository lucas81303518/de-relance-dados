"""Faz as contas que o jogo descreve nos arquivos dele.

Cada fórmula vira um dicionário {de onde vem: quanto}: `""` é a parte fixa e, por exemplo,
`"ap"` é quanto ela soma por ponto de Poder de Habilidade. Comparar o resultado, e não o
arquivo, evita tomar por mudança o que a Riot só escreveu de outro jeito.
"""

from functools import cache

NIVEIS = 18
FIXO = ""

# mStat -> (total, base, adicional). Só entram os que foram conferidos com os textos do jogo.
_ATRIBUTOS = {
    0: "ap",
    1: "armadura",
    2: "ad",
    4: "velocidade_de_ataque",
    6: "resistencia",
    7: "velocidade",
    8: "critico",
    9: "dano_critico",
    12: "vida",
    29: "letalidade",
}
_PARTES = {0: "", 1: "_base", 2: "_adicional"}


class SemConta(Exception):
    """A fórmula usa algo que este programa não conhece: não dá para comparar."""


def fnv(nome: str) -> str:
    """O código com que o jogo guarda um nome que não veio escrito."""
    codigo = 0x811C9DC5
    for letra in nome.lower().encode():
        codigo = ((codigo ^ letra) * 0x01000193) & 0xFFFFFFFF
    return f"{{{codigo:08x}}}"


# O CommunityDragon vai descobrindo os nomes: o mesmo campo vem como código em um patch e com nome
# no outro. Aqui está como este programa chama cada um que usa.
_NOMES = """
    name mName values mValues mValue value baseValue DataValues mDataValues mSpellCalculations
    mItemCalculations StringCalculations mRangedMultiplier mEffectAmount mEffectIndex
    mFormulaParts mMultiplier mModifiedGameCalculation mDefaultGameCalculation mDisplayAsPercent
    mOverrideSpellLevel mStat statType mStatFormula OutputType mBreakpoints mLevel level
    mAdditionalBonusAtThisLevel mBonusPerLevelAtAndAfter mLevel1Value mInitialBonusPerLevel
    mStartValue mEndValue mScaleByStatProgressionMultiplier StartDataValue EndDataValue
    mSubparts mSubpart mFloor mCeiling mSpellCalculationKey SourceObject DataValue mNumber
    mCoefficient Coefficient mDataValue mPart1 mPart2 mSpell mChildSpells spells
    mCharacterPassiveSpell mClientData mTooltipData mLocKeys mLists LevelUp Elements levelCount
    type typeIndex nameOverride Style multiplier Cooldown cooldownTime mAmmoRechargeTime
    manaValues mana castRange castRangeDisplayOverride primaryAbilityResource arType
    baseHPModifiable hpPerLevelModifiable baseStaticHPRegenModifiable hpRegenPerLevelModifiable
    baseDamageModifiable damagePerLevelModifiable baseArmorModifiable armorPerLevelModifiable
    baseMR mrPerLevel baseMoveSpeedModifiable attackRangeModifiable attackSpeedModifiable
    attackSpeedRatioModifiable attackSpeedPerLevelModifiable itemID mItemGroups mMaxGroupOwnable
    mItemDataClient keyTooltip keyTooltipExtended keyTooltipExtendedBelowLine AbilityObject
    GameCalculation GameCalculationModified GameCalculationConditional {9823b29a} {ae9b464d}
    {b0d8b2ac} {91d404a5} {bbd778a2} {b2cd0eb0} {e9a3c91d} {726ee5cd} {6216bf7b} {c4ab3550}
    {3a509002}
""".split()  # noqa: SIM905


@cache
def _como_aqui(nome: str) -> str:
    codigos = {um if um.startswith("{") else fnv(um): um for um in (*_NOMES, *Fonte._PARTES)}
    return codigos.get(nome if nome.startswith("{") else fnv(nome), nome)


def arrumar(objeto: dict) -> dict:
    """Deixa os campos de um objeto do jogo com os nomes deste programa."""
    certo = {_como_aqui(nome): valor for nome, valor in objeto.items()}
    if isinstance(certo.get("__type"), str):
        certo["__type"] = _como_aqui(certo["__type"])
    return certo


def _numero(valor, padrao=0.0) -> float:
    """Número do arquivo, sem a sujeira de quem guarda em 32 bits (0.2999999 é 0.3)."""
    if valor is None:
        return padrao
    if isinstance(valor, dict):
        return _numero(valor.get("baseValue"), padrao)
    return float(f"{float(valor):.6g}")


def _limpo(soma: dict) -> dict:
    return {de: valor for de, valor in soma.items() if abs(valor) > 1e-9}


def somar(a: dict, b: dict) -> dict:
    total = dict(a)
    for de, valor in b.items():
        total[de] = total.get(de, 0.0) + valor
    return _limpo(total)


def vezes(a: dict, b: dict) -> dict:
    total = {}
    for de_a, valor_a in a.items():
        for de_b, valor_b in b.items():
            de = "*".join(sorted(parte for parte in (de_a, de_b) if parte))
            total[de] = total.get(de, 0.0) + valor_a * valor_b
    return _limpo(total)


def _crescimento(nivel: int) -> float:
    """Quanto do caminho até o nível 18 já foi andado, na curva dos atributos."""
    return (nivel - 1) * (0.7025 + 0.0175 * (nivel - 1)) / (NIVEIS - 1)


class Fonte:
    """Uma habilidade ou um item: guarda os números dele e faz as contas.

    `irmas` são as outras habilidades do mesmo campeão, que algumas fórmulas consultam.
    """

    def __init__(self, dados: list, calculos: dict, efeitos: list, irmas: dict | None = None):
        self.dados = {}
        for dado in dados or ():
            nome = dado.get("name") or dado.get("mName")
            valores = dado.get("values") or dado.get("mValues")
            if valores is None:
                valores = [dado.get("mValue")]
            if nome:
                self.dados[nome.lower()] = [_numero(valor) for valor in valores] or [0.0]
        self.calculos = {nome.lower(): conta for nome, conta in (calculos or {}).items()}
        self.efeitos = [
            [_numero(valor) for valor in (efeito or {}).get("value") or ()]
            for efeito in efeitos or ()
        ]
        self.irmas = irmas if irmas is not None else {}
        self.de_longe = False  # alguns itens valem menos para quem ataca à distância

    # Cada valor tem uma posição para "ainda não aprendi" (a 0) e uma por posto.
    @staticmethod
    def _no_posto(valores: list, posto: int) -> float:
        if not valores:
            return 0.0
        return valores[min(posto, len(valores) - 1)]

    def _achar(self, nome: str, onde: dict):
        """O nome pode estar escrito de um lado e em código do outro."""
        chave = nome.lower()
        if chave in onde:
            return onde[chave]
        if chave.startswith("{"):
            return next((valor for outro, valor in onde.items() if fnv(outro) == chave), None)
        return onde.get(fnv(chave))

    def tem(self, nome: str) -> bool:
        return (
            self._achar(nome, self.dados) is not None
            or self._achar(nome, self.calculos) is not None
            or self._efeito(nome) is not None
        )

    def conta(self, nome: str) -> dict | None:
        return self._achar(nome, self.calculos)

    def e_conta(self, nome: str) -> bool:
        return self.conta(nome) is not None

    def _efeito(self, nome: str) -> list | None:
        """`Effect3Amount`, `e3`: o terceiro valor da lista antiga da habilidade."""
        numero = nome.lower().removeprefix("effect").removesuffix("amount").removeprefix("e")
        if numero.isdigit() and 0 < int(numero) <= len(self.efeitos):
            return self.efeitos[int(numero) - 1]
        return None

    def dado(self, nome: str, posto: int) -> float:
        valores = self._achar(nome, self.dados)
        if valores is None:
            raise SemConta(f"valor {nome}")
        return self._no_posto(valores, posto)

    def valor(self, nome: str, posto: int, nivel: int = 1) -> dict:
        """O que o jogo mostraria no lugar deste nome."""
        conta = self._achar(nome, self.calculos)
        if conta is not None:
            return self._calculo(conta, posto, nivel, 0)
        valores = self._achar(nome, self.dados)
        if valores is None:
            valores = self._efeito(nome)
        if valores is None:
            raise SemConta(nome)
        return _limpo({FIXO: self._no_posto(valores, posto)})

    def em_porcentagem(self, nome: str) -> bool:
        conta = self._achar(nome, self.calculos)
        for _ in range(5):
            if conta is None:
                return False
            if conta.get("mDisplayAsPercent"):
                return True
            outro = conta.get("mModifiedGameCalculation") or conta.get("mDefaultGameCalculation")
            conta = self._achar(outro, self.calculos) if outro else None
        return False

    def usados(self, nome: str) -> set[str]:
        """Os valores de que esta conta depende, para não contar a mesma mudança duas vezes."""
        conta = self._achar(nome, self.calculos)
        if conta is None:
            return {nome.lower()}
        achados, fila, vistos = set(), [conta], set()
        while fila:
            atual = fila.pop()
            if isinstance(atual, list):
                fila += atual
            elif isinstance(atual, dict):
                fila += atual.values()
                if "mEffectIndex" in atual:
                    achados.add(f"effect{atual['mEffectIndex']}amount")
            elif isinstance(atual, str) and atual not in vistos:
                vistos.add(atual)
                outra = self._achar(atual, self.calculos)
                if outra is not None:
                    fila.append(outra)
                elif self._achar(atual, self.dados) is not None:
                    achados.add(atual.lower())
        return achados

    def _calculo(self, conta: dict, posto: int, nivel: int, fundo: int) -> dict:
        if fundo > 12:
            raise SemConta("conta que volta para ela mesma")
        fundo += 1
        tipo = conta.get("__type")
        if tipo in ("GameCalculation", "{e9a3c91d}"):
            total = {}
            for parte in conta.get("mFormulaParts") or ():
                total = somar(total, self._parte(parte, posto, nivel, fundo))
            multiplicadores = [conta.get("mMultiplier")]
            if self.de_longe:
                multiplicadores.append(conta.get("mRangedMultiplier"))
            for multiplicador in filter(None, multiplicadores):
                total = vezes(total, self._parte(multiplicador, posto, nivel, fundo))
            return total
        if tipo == "GameCalculationModified":
            posto = conta.get("mOverrideSpellLevel") or posto
            total = self._outra(conta.get("mModifiedGameCalculation"), posto, nivel, fundo)
            return vezes(total, self._parte(conta["mMultiplier"], posto, nivel, fundo))
        if tipo == "GameCalculationConditional":
            padrao = conta.get("mDefaultGameCalculation")
            return self._outra(padrao, posto, nivel, fundo) if padrao else {}
        raise SemConta(f"conta {tipo}")

    def _outra(self, nome: str | None, posto: int, nivel: int, fundo: int) -> dict:
        conta = self._achar(nome, self.calculos) if nome else None
        if conta is None:
            raise SemConta(f"conta {nome}")
        return self._calculo(conta, posto, nivel, fundo)

    def _parte(self, parte: dict, posto: int, nivel: int, fundo: int) -> dict:
        if fundo > 12:
            raise SemConta("conta que volta para ela mesma")
        fundo += 1
        tipo = parte.get("__type")
        faca = self._PARTES.get(tipo)
        if faca is None:
            raise SemConta(f"parte {tipo}")
        return _limpo(faca(self, parte, posto, nivel, fundo))

    def _atributo(self, parte: dict) -> str:
        numero = parte.get("mStat", parte.get("statType")) or 0
        forma = parte.get("mStatFormula", parte.get("OutputType")) or 0
        return _ATRIBUTOS.get(numero, f"atributo{numero}") + _PARTES.get(forma, f"_{forma}")

    def _degraus(self, inicio, por_nivel, degraus, nivel) -> dict:
        """Sobe `por_nivel` a cada nível; cada degrau soma algo e pode trocar o ritmo."""
        total = inicio
        for atual in range(2, nivel + 1):
            for em, soma, ritmo in degraus:
                if em == atual:
                    total += soma
                    por_nivel = ritmo
            total += por_nivel
        return {FIXO: total}

    def _p_degraus(self, p, posto, nivel, fundo):
        degraus = [
            (
                degrau.get("mLevel") or 1,
                _numero(degrau.get("mAdditionalBonusAtThisLevel")),
                _numero(degrau.get("mBonusPerLevelAtAndAfter")),
            )
            for degrau in p.get("mBreakpoints") or ()
        ]
        return self._degraus(
            _numero(p.get("mLevel1Value")), _numero(p.get("mInitialBonusPerLevel")), degraus, nivel
        )

    def _p_degraus_por_dado(self, p, posto, nivel, fundo):
        def dado(chave, onde=p):
            return self.dado(onde[chave], posto) if onde.get(chave) else 0.0

        degraus = [
            (d.get("level") or 1, dado("{ae9b464d}", d), dado("{b0d8b2ac}", d))
            for d in p.get("{9823b29a}") or ()
        ]
        return self._degraus(dado("{91d404a5}"), dado("{bbd778a2}"), degraus, nivel)

    def _p_por_nivel(self, p, posto, nivel, fundo):
        ritmo = self.dado(p["{b2cd0eb0}"], posto)
        return {FIXO: self.dado(p["{91d404a5}"], posto) + ritmo * (nivel - 1)}

    def _p_entre_niveis(self, p, posto, nivel, fundo):
        inicio, fim = _numero(p.get("mStartValue")), _numero(p.get("mEndValue"))
        andou = (nivel - 1) / (NIVEIS - 1)
        if p.get("mScaleByStatProgressionMultiplier"):
            andou = _crescimento(nivel)
        return {FIXO: inicio + (fim - inicio) * andou}

    def _p_entre_dados(self, p, posto, nivel, fundo):
        inicio, fim = self.dado(p["StartDataValue"], posto), self.dado(p["EndDataValue"], posto)
        return {FIXO: inicio + (fim - inicio) * (nivel - 1) / (NIVEIS - 1)}

    def _p_limitada(self, p, posto, nivel, fundo):
        total = self._p_soma(p, posto, nivel, fundo)
        if set(_limpo(total)) - {FIXO}:
            return total
        valor = total.get(FIXO, 0.0)
        if p.get("mFloor") is not None:
            valor = max(valor, _numero(p["mFloor"]))
        if p.get("mCeiling") is not None:
            valor = min(valor, _numero(p["mCeiling"]))
        return {FIXO: valor}

    def _p_soma(self, p, posto, nivel, fundo):
        total = {}
        for parte in p.get("mSubparts") or ():
            total = somar(total, self._parte(parte, posto, nivel, fundo))
        return total

    def _p_outra_conta(self, p, posto, nivel, fundo):
        return self._outra(p.get("mSpellCalculationKey"), posto, nivel, fundo)

    def _p_de_outra_habilidade(self, p, posto, nivel, fundo):
        irma = self.irmas.get(p.get("SourceObject", "").split("/")[-1].lower())
        if irma is None:
            raise SemConta(p.get("SourceObject"))
        return {FIXO: irma.dado(p["DataValue"], posto)}

    def _p_efeito(self, p, posto, nivel, fundo):
        valores = self._efeito(f"e{p.get('mEffectIndex') or 0}")
        if valores is None:
            raise SemConta("efeito")
        return {FIXO: self._no_posto(valores, posto)}

    def _p_lista(self, p, posto, nivel, fundo):
        valores = [_numero(valor) for valor in p.get("values") or ()]
        return {FIXO: self._no_posto(valores, nivel)}

    # fmt: off
    _PARTES = {  # noqa: RUF012
        "NamedDataValueCalculationPart":
            lambda s, p, r, n, f: {FIXO: s.dado(p["mDataValue"], r)},
        "NumberCalculationPart":
            lambda s, p, r, n, f: {FIXO: _numero(p.get("mNumber"))},
        "StatByCoefficientCalculationPart":
            lambda s, p, r, n, f: {s._atributo(p): _numero(p.get("mCoefficient"), 1.0)},
        "StatByNamedDataValueCalculationPart":
            lambda s, p, r, n, f: {s._atributo(p): s.dado(p["mDataValue"], r)},
        "StatBySubPartCalculationPart":
            lambda s, p, r, n, f: vezes({s._atributo(p): 1.0}, s._parte(p["mSubpart"], r, n, f)),
        "AbilityResourceByCoefficientCalculationPart":
            lambda s, p, r, n, f: {
                "mana" + _PARTES.get(p.get("mStatFormula") or 0, ""): _numero(p.get("mCoefficient"))
            },
        "BuffCounterByCoefficientCalculationPart":
            lambda s, p, r, n, f: {"acumulo": _numero(p.get("mCoefficient"))},
        "BuffCounterByNamedDataValueCalculationPart":
            lambda s, p, r, n, f: {"acumulo": s.dado(p["mDataValue"], r)},
        "PercentageOfBuffNameElapsed":
            lambda s, p, r, n, f: {"tempo": _numero(p.get("Coefficient"))},
        "ByItemEpicnessCountCalculationPart":
            lambda s, p, r, n, f: {"lendarios": _numero(p.get("Coefficient"), 1.0)},
        "CooldownMultiplierCalculationPart": lambda s, p, r, n, f: {FIXO: 1.0},
        "ProductOfSubPartsCalculationPart":
            lambda s, p, r, n, f: vezes(
                s._parte(p["mPart1"], r, n, f), s._parte(p["mPart2"], r, n, f)
            ),
        "SumOfSubPartsCalculationPart": _p_soma,
        "ClampSubPartsCalculationPart": _p_limitada,
        "ByCharLevelInterpolationCalculationPart": _p_entre_niveis,
        "ByCharLevelBreakpointsCalculationPart": _p_degraus,
        "ByCharLevelFormulaCalculationPart": _p_lista,
        "EffectValueCalculationPart": _p_efeito,
        "{f3cbe7b2}": _p_outra_conta,
        "{ee18a47b}": _p_entre_dados,
        "{4ce08984}": _p_degraus_por_dado,
        "{b22609db}": _p_por_nivel,
        "{9e9e2e5c}": _p_de_outra_habilidade,
    }
    # fmt: on
