"""Lê os textos do jogo para saber o que cada número significa e se mais é melhor.

O texto diz "causa <magicDamage>@Dano@ de Dano Mágico</magicDamage> e @Lento*100@% de
Lentidão por @Tempo@s". Cada `@Nome@` é um número dos arquivos; o que vem em volta dá o nome
dele em português. Sem nome claro, o número fica sem sentido e vira aviso para revisão.
"""

import re
from dataclasses import dataclass

MELHOR_MAIS, MELHOR_MENOS, NAO_SEI = 1, -1, 0
ATIVA = "ativa"


@dataclass(frozen=True)
class Rotulo:
    nome: str
    sentido: int = NAO_SEI
    # "da Vida máxima", quando o número é uma parte de alguma coisa.
    de_que: str = ""


@dataclass(frozen=True)
class Mostra:
    """Um número que aparece no texto."""

    nome: str
    fator: float
    unidade: str  # "%", "s" ou nada
    rotulo: Rotulo | None
    # De outra habilidade, quando o texto a cita: `@spell.AhriQ:Dano@`.
    habilidade: str = ""
    # A passiva ou a ativa do item em que o número aparece.
    parte: str = ""


_MOSTRA = re.compile(
    r"@(?:spell\.(?P<hab>[\w]+):)?(?P<nome>[\w{}]+?)(?:\.\d+)?(?:\s*\*\s*(?P<fator>-?[\d.]+))?@"
    r"(?P<un>\s?%|s\b)?",
    re.IGNORECASE,
)
_INCLUI = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")
_MARCA = re.compile(r"<(/?)([\w.]+)[^>]*>")
_ICONE = re.compile(r"%i:\w+%\s?")

# O jogo preenche estes sozinho; recarga, custo e alcance são comparados à parte.
GERAIS = frozenset(
    {
        *("cooldown", "cost", "basecost", "ammorechargetime", "castrange", "maxammo"),
        *("abilityresourcename", "spellmodifierdescriptionappend"),
    }
)

# Números que só valem na Arena, no ARAM e em modos passageiros.
OUTRO_MODO = re.compile(r"cherry|arena|aram|strawberry|kiwi|ultbook|nexusblitz", re.IGNORECASE)

# O que vem logo depois do número: "40% de Lentidão", "20 de Armadura".
_DEPOIS = (
    (r"de dano de ataque", "Dano de Ataque", 1),
    (r"de poder de habilidade", "Poder de Habilidade", 1),
    (r"de dano (?:adicional|aumentado|a mais)|a mais de dano|de aumento de dano", "Dano extra", 1),
    (r"a menos de dano|de redução de dano|de dano (?:\w+ )?reduzido", "Redução de dano", 1),
    (r"de dano", "Dano", 1),
    (r"de (?:cura|vida restaurada)", "Cura", 1),
    (r"de vida máxima", "Vida máxima", 1),
    (r"de vida", "Vida", 1),
    (r"de escudo", "Escudo", 1),
    (r"de lentidão", "Lentidão", 1),
    (r"de velocidade de movimento", "Velocidade de Movimento", 1),
    (r"de velocidade de ataque", "Velocidade de Ataque", 1),
    (r"de armadura e resist", "Armadura e Resistência Mágica", 1),
    (r"de armadura", "Armadura", 1),
    (r"de resistência mágica", "Resistência Mágica", 1),
    (r"de roubo de vida", "Roubo de Vida", 1),
    (r"de vampirismo universal", "Vampirismo Universal", 1),
    (r"de letalidade", "Letalidade", 1),
    (r"de chance de acerto crítico", "Chance de Acerto Crítico", 1),
    (r"de (?:aceleração|velocidade) de habilidade", "Aceleração de Habilidade", 1),
    (r"de tenacidade", "Tenacidade", 1),
    (r"(?:de|do) alcance", "Alcance", 1),
    (r"d[eo] (?:tempo de )?recarga", "Recarga devolvida", 1),
    (r"de mana", "Mana", 1),
    (r"de energia", "Energia", 1),
    (r"de ouro", "Ouro", 1),
)
# O que vem logo antes: "reduz a Armadura em 20%".
_ANTES = (
    (r"(?:tempo de )?recarga\S* (?:\w+ ){0,5}?em$", "Redução da recarga", 1),
    (r"reduz\w* (?:a |o )?armadura (?:\w+ ){0,4}?em$", "Armadura tirada do alvo", 1),
    (r"(?:lentidão|velocidade de movimento) (?:\w+ ){0,3}?em$", "Lentidão", 1),
    (r"dano (?:sofrido )?(?:\w+ ){0,3}?(?:reduzido|diminui\w*) (?:\w+ ){0,3}?em$", "", 0),
    (
        r"dano (?:\w+ ){0,4}?aument\w+ em$|aumenta\w* (?:o |esse |seu )?dano\b.{0,25} em$",
        "Dano extra",
        1,
    ),
    (r"cura\w* (?:\w+ ){0,4}?aument\w+ em$", "Cura extra", 1),
)
# Um tempo ganha nome pelo que ele prolonga. O verbo no infinitivo fica de fora: em "ao
# Imobilizar um inimigo, recebe por 8 s", os 8 s são do que se recebe.
_EFEITOS = (
    (r"lentidão", "Duração da Lentidão", 1),
    (r"atordoa(?:mento|d[oa]s?|ndo|m)?", "Duração do Atordoamento", 1),
    (r"enra[ií]z(?:amento|ad[oa]s?|ando|am?)", "Duração do enraizamento", 1),
    (r"silenci(?:o|ad[oa]s?|ando|am?)|silêncio", "Duração do silêncio", 1),
    (r"temor|medo|apavora(?:d[oa]s?|ndo|m)?", "Duração do Temor", 1),
    (r"encanta(?:mento|d[oa]s?|ndo|m)?", "Duração do encantamento", 1),
    (r"arremess(?:ad[oa]s?|ando|am?)\b(?=.{0,30} ao ar| para o ar)", "Tempo no ar", 1),
    (r"provoca(?:ção|d[oa]s?|ndo|m)?", "Duração da provocação", 1),
    (r"suprim(?:id[oa]s?|indo|em?)|supressão", "Duração da supressão", 1),
    (r"sono|adormecid[oa]s?|adormece(?:ndo|m)?", "Duração do sono", 1),
    (r"imobiliza(?:ção|d[oa]s?|ndo|m)?", "Duração da imobilização", 1),
    (r"desarma(?:d[oa]s?|ndo|m)?", "Duração do desarme", 1),
    (r"(?:de|um) escudo(?: mágico| físico)?", "Duração do escudo", 1),
    (
        r"invisível|invisíveis|invisibilidade|camuflad[oa]s?|camuflagem",
        "Duração da invisibilidade",
        1,
    ),
    (r"invulner[áa]\w*|imbatível|estase", "Duração da proteção", 1),
    (r"velocidade de movimento", "Duração da velocidade", 1),
    (r"velocidade de ataque", "Duração da Velocidade de Ataque", 1),
)
# A marca de cor em volta do número, quando as palavras não bastam.
_MARCAS = {
    "magicdamage": Rotulo("Dano", 1),
    "physicaldamage": Rotulo("Dano", 1),
    "truedamage": Rotulo("Dano", 1),
    "healing": Rotulo("Cura", 1),
    "heal": Rotulo("Cura", 1),
    "lifesteal": Rotulo("Roubo de Vida", 1),
    "omnivamp": Rotulo("Vampirismo Universal", 1),
    "shield": Rotulo("Escudo", 1),
    "speed": Rotulo("Velocidade de Movimento", 1),
    "attackspeed": Rotulo("Velocidade de Ataque", 1),
    "scalearmor": Rotulo("Armadura", 1),
    "scalemr": Rotulo("Resistência Mágica", 1),
    "scaleap": Rotulo("Poder de Habilidade", 1),
    "scalead": Rotulo("Dano de Ataque", 1),
    "scalehealth": Rotulo("Vida", 1),
    "scalelethality": Rotulo("Letalidade", 1),
    "armorpen": Rotulo("Penetração de Armadura", 1),
    "magicpen": Rotulo("Penetração Mágica", 1),
}
# Nomes em inglês dos números que o texto não explica. Só os que não deixam dúvida.
_INGLES = (
    (r"monster.*(?:damage|mod|bonus|cap)|(?:damage|bonus|cap).*monster", "Dano em monstros", 1),
    (r"minion.*(?:damage|mod)|(?:damage|mod).*minion", "Dano em tropas", 1),
    (r"cooldown|\bcd\b", "Recarga", -1),
    (r"slow.*duration", "Duração da Lentidão", 1),
    (r"stun.*duration", "Duração do Atordoamento", 1),
    (r"(?:root|snare).*duration", "Duração do enraizamento", 1),
    (r"charm.*duration", "Duração do encantamento", 1),
    (r"(?:fear|flee).*duration", "Duração do Temor", 1),
    (r"shield.*duration", "Duração do escudo", 1),
    (r"slow(?:amount|percent|potency|strength)?$", "Lentidão", 1),
    (r"shield(?:amount|strength|base|ratio)?$|^base_?shield", "Escudo", 1),
    (r"heal(?:ing|amount|base)?$|^base_?heal", "Cura", 1),
    (r"^(?:base_?|total_?)?damage(?:_?base)?$", "Dano", 1),
)
_PARTE_DE = re.compile(
    r"^ ?(d[ao]s? (?:seu |sua |dele |dela )?(?:vida|mana|armadura|resistência mágica)"
    r"(?: (?:máxim[ao]|atual|perdida|ausente|adicional|faltante|total|base))?)",
    re.IGNORECASE,
)


def _sem_marcas(texto: str) -> str:
    return re.sub(r"\s+", " ", _ICONE.sub("", _MARCA.sub("", texto.replace("<br>", ". "))))


def inteiro(textos: dict, chave: str | None, fundo: int = 0) -> str:
    """O texto com os pedaços que ele inclui de outros (`{{ Item_Cooldown }}`)."""
    texto = textos.get((chave or "").lower()) or ""
    if fundo > 4:
        return texto

    def trocar(achado):
        pedaco = achado[1].strip().lower()
        if "@" not in pedaco:
            return inteiro(textos, pedaco, fundo + 1)
        # O nome depende de algo da partida (corpo a corpo, forma, postos): vale cada um.
        achados = []
        for opcao in range(5):
            um = inteiro(textos, re.sub(r"@[^@]*@", str(opcao), pedaco), fundo + 1)
            if um and um not in achados:
                achados.append(um)
        return " / ".join(achados)

    return _INCLUI.sub(trocar, texto)


def rotulo_pelo_nome(nome: str) -> Rotulo | None:
    """O que o nome do número em inglês deixa claro."""
    simples = nome.lower().replace("_", "")
    for padrao, rotulo, sentido in _INGLES:
        if re.search(padrao, simples):
            return Rotulo(rotulo, sentido)
    return None


def _rotular(antes: str, depois: str, marca: str, unidade: str, nome: str) -> Rotulo | None:
    rotulo = _pelas_palavras(antes, depois, marca, unidade, nome)
    if rotulo and rotulo.nome == "Recarga" and unidade != "s":
        return Rotulo("Redução da recarga", MELHOR_MAIS) if unidade == "%" else None
    return rotulo


def _pelas_palavras(antes: str, depois: str, marca: str, unidade: str, nome: str) -> Rotulo | None:
    frase = re.split(r"[.!?:](?:\s|$)", antes.lower())[-1].rstrip()
    depois = depois.lower()
    if unidade == "s":
        return _rotular_tempo(frase, depois) or rotulo_pelo_nome(nome) or Rotulo("Duração")
    de_que = ""
    if parte := _PARTE_DE.match(depois):
        de_que = parte[1]
        for palavra in ("vida", "mana", "armadura", "resistência mágica"):
            de_que = de_que.replace(palavra, palavra[0].upper() + palavra[1:])
        depois = depois[parte.end() :]
        if achado := re.match(r" ?(?:dele |dela |do alvo )?(?:como|em) (dano|escudo|cura)", depois):
            return Rotulo(achado[1].capitalize(), MELHOR_MAIS, de_que)
        if marca in ("magicdamage", "physicaldamage", "truedamage"):
            return Rotulo("Dano", MELHOR_MAIS, de_que)
        if marca == "healing":
            return Rotulo("Cura", MELHOR_MAIS, de_que)
        return None
    if re.search(r"\ba cada$", frase):
        return None  # "1% a cada 5%": aqui menos é mais, e a frase ficaria confusa
    if achado := re.match(
        r" ?de dano(?: físico| mágico| verdadeiro)?(?: adicional)? (?:a|contra|em) "
        r"(não campeões|tropas e monstros|monstros|tropas)",
        depois,
    ):
        quem = achado[1].replace("não campeões", "tropas e monstros")
        return Rotulo(f"Dano em {quem}", MELHOR_MAIS)
    if achado := re.match(r" ?do dano (?:normal|total|original|base)", depois):
        return Rotulo("Dano", MELHOR_MAIS, achado[0].strip())
    if re.search(r"ao contato.{0,25} com$", frase) and re.match(r" ?de (?:eficácia|dano)", depois):
        return Rotulo("Força dos efeitos ao contato", MELHOR_MAIS)
    limite = re.search(r"\b(?:menos|mais|abaixo|acima|mínimo) (?:de|do que)$", frase)
    if limite and (achado := re.match(r" ?d[ae] (vida|mana)(?: máxim[ao])?", depois)):
        return Rotulo(f"Limite de {achado[1].capitalize()}")
    for padrao, rotulo, sentido in _DEPOIS:
        if re.match(r" ?(?:%i:\w+% ?)?" + f"(?:{padrao})", depois):
            # "reduz em 20 de Armadura" também é bom para quem usa; "perde" não é.
            if re.search(r"\b(?:perde\w*|custa\w*|gasta\w*)\b[^,]*$", frase):
                return Rotulo(rotulo)
            return Rotulo(rotulo, sentido)
    for padrao, rotulo, sentido in _ANTES:
        if re.search(padrao, frase):
            return Rotulo(rotulo, sentido) if rotulo else None
    if marca in _MARCAS:
        return _MARCAS[marca]
    return rotulo_pelo_nome(nome)


def _rotular_tempo(frase: str, depois: str) -> Rotulo | None:
    if re.match(r" ?(?:de )?(?:tempo de )?recarga", depois):
        return Rotulo("Recarga", MELHOR_MENOS)
    if re.search(r"recarga\S* (?:\S+ ){0,6}?em$", frase):
        return Rotulo("Redução da recarga", MELHOR_MAIS)
    if re.search(r"recarga\S* (?:\S+ ){0,3}?de$", frase):
        return Rotulo("Recarga", MELHOR_MENOS)
    if re.search(r"(?:após|depois de|a cada|sem sofrer|nos últimos|dentro de)[^,]{0,40}$", frase):
        return None
    # "Ao causar Lentidão, recebe velocidade por 8 s": o começo é só o gatilho.
    frase = re.sub(r"^\s*(?:ao|aos|após|depois de|quando|se|sempre que)\b[^,]*,", "", frase)
    # O efeito mais perto do tempo é o que ele mede.
    perto = None
    for padrao, rotulo, sentido in _EFEITOS:
        for achado in re.finditer(rf"\b(?:{padrao})\b", frase):
            if perto is None or achado.end() > perto[0]:
                perto = (achado.end(), Rotulo(rotulo, sentido))
    if perto and len(frase) - perto[0] <= 60:
        return perto[1]
    return None


def mostras(texto: str) -> list[Mostra]:
    """Todos os números que o texto mostra, na ordem."""
    achadas, pilha, parte = [], [], ""
    marcas = list(_MARCA.finditer(texto))
    proxima = 0
    for achado in _MOSTRA.finditer(texto):
        while proxima < len(marcas) and marcas[proxima].start() < achado.start():
            marca = marcas[proxima]
            nome = marca[2].lower()
            proxima += 1
            if nome == "br":
                continue
            if marca[1]:
                if nome in pilha:
                    pilha.remove(nome)
            else:
                pilha.append(nome)
                fim = texto.find(f"</{marca[2]}>", marca.end())
                if nome in ("passive", "active") and fim > 0:
                    # Só o título, no começo da linha, abre outra passiva ou ativa.
                    comeco = re.sub(r"%i:\w+%$", "", texto[: marca.start()].rstrip()).rstrip()
                    if not comeco or comeco.endswith(("<br>", "<li>")):
                        parte = _sem_marcas(texto[marca.end() : fim]).strip(" :")
                        if re.match(r"ativos?\b", parte, re.IGNORECASE):
                            parte = ATIVA  # o título não diz o nome
        nome = achado["nome"]
        if re.fullmatch(r"f\d+(?:\.\d+)?", nome, re.IGNORECASE):
            continue  # só existe com a partida em andamento
        unidade = (achado["un"] or "").strip()
        marca = next((m for m in reversed(pilha) if m in _MARCAS), "")
        antes = _sem_marcas(_MOSTRA.sub("0", texto[: achado.start()]))[-160:]
        depois = _sem_marcas(_MOSTRA.sub("0", texto[achado.end() :]))[:80]
        achadas.append(
            Mostra(
                nome,
                float(achado["fator"] or 1),
                unidade,
                _rotular(antes, depois, marca, unidade, nome),
                (achado["hab"] or "").lower(),
                parte,
            )
        )
    return achadas
