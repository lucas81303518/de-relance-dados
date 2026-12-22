"""As regras que dependem do patch: o que dá para deduzir, deduz-se; o resto vem de `manual.json`.

O que é deduzido sai de fatos do jogo (em que grupo o item está, o que a descrição oficial diz).
O que mudou perto de uma regra escrita à mão vira um aviso para uma pessoa conferir.
"""

import re
import unicodedata

from .fontes import Patch, SemArquivo
from .formulas import fnv
from .itens import do_mapa, texto

_PRECO_DE_ITEM_PRONTO = 2000
_ESCUDO = re.compile(r"<shield\b", re.IGNORECASE)
_CURA = re.compile(r"<(?:healing|lifesteal|omnivamp)\b", re.IGNORECASE)
# Feridas Dolorosas: o jogo chama o efeito de "Ferimento", e o nome da passiva às vezes aparece.
_CORTA_CURA = re.compile(r"Ferimento|Feridas Dolorosas", re.IGNORECASE)
_ATRIBUTOS = re.compile(r"<stats>(.*?)</stats>", re.IGNORECASE | re.DOTALL)
_TENACIDADE = re.compile(r"Tenacidade", re.IGNORECASE)
_MERCURIO = "Items/ItemGroups/Quicksilver"
_POUCOS_PROXIMOS = 3  # patches no calendário: daí em diante, a issue pede os do ano seguinte

# Só para o arquivo ficar legível: grupo novo sai com o código que o jogo usa, e vale igual.
_NOMES_DOS_GRUPOS = {
    "Items/ItemGroups/Boots": "botas",
    "Items/ItemGroups/BootsWithoutActives": "botas sem efeito ativo",
    "Items/ItemGroups/LastWhisper": "penetração de armadura",
    "Items/ItemGroups/VoidPen": "penetração mágica",
    "Items/ItemGroups/CleaveItems": "hidras",
    "Items/ItemGroups/LifelineItems": "salva-vidas",
    "Items/ItemGroups/ImmolateItems": "imolação",
    "Items/ItemGroups/TearItems": "lágrima",
    "Items/ItemGroups/Glory": "glória",
    "Items/ItemGroups/EternityItems": "eternidade",
    "Items/ItemGroups/Quicksilver": "mercúrio",
    "Items/ItemGroups/DoransItems": "doran",
    "Items/ItemGroups/GoldItems": "itens de ouro",
    "Items/ItemGroups/Potion": "poções",
    "Items/ItemGroups/GuardianItems": "guardião",
    "{8b55a7b3}": "lâmina arcana",
    "{3fcdbdac}": "anular",
    "{87f1e822}": "espinhos",
    "{1b1c30d5}": "impulso",
}
# Item novo destes grupos responde à mesma situação que os outros do grupo.
_EFEITO_DO_GRUPO = {
    "{8875daa8}": ("cura", "Corta a cura do inimigo"),
    "{3fcdbdac}": ("magico", "Bloqueia uma habilidade"),
    "Items/ItemGroups/Quicksilver": ("controle", "Tira você do controle de grupo"),
}


def normalizar(nome: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", sem_acento.lower())


def _como_aqui(grupo: str) -> str:
    """O CommunityDragon pode passar a saber o nome de um grupo que hoje só tem código."""
    codigo = fnv(grupo)
    return codigo if codigo in _NOMES_DOS_GRUPOS or codigo in _EFEITO_DO_GRUPO else grupo


def _do_grupo(patch: Patch) -> dict[str, set[int]]:
    """{grupo do jogo: itens do Summoner's Rift que estão nele}."""
    grupos = {}
    # Aqui entram também os que só aparecem por transformação, como Muramana.
    ids = {int(codigo) for codigo in do_mapa(patch.itens)}
    for objeto in patch.itens_do_jogo.values():
        if isinstance(objeto, dict) and objeto.get("itemID") in ids:
            for grupo in objeto.get("mItemGroups") or ():
                grupos.setdefault(_como_aqui(grupo), set()).add(objeto["itemID"])
    return grupos


def grupos(patch: Patch) -> dict[str, list[int]]:
    """Os grupos em que só cabe um item por jogador, como o próprio jogo os define."""
    unicos = {
        _como_aqui(nome)
        for nome, regra in patch.itens_do_jogo.items()
        if isinstance(regra, dict) and regra.get("mMaxGroupOwnable") == 1
    }
    achados = {}
    for grupo, ids in _do_grupo(patch).items():
        if grupo in unicos and len(ids) > 1:
            achados[_NOMES_DOS_GRUPOS.get(grupo, grupo)] = sorted(ids)
    return dict(sorted(achados.items()))


def dao_escudo(patch: Patch, manual: dict) -> list[int]:
    """Itens prontos cuja descrição oficial diz que dão escudo."""
    fora = manual["escudo_que_nao_conta"]
    return sorted(
        int(codigo)
        for codigo, item in do_mapa(patch.itens).items()
        if item["gold"]["total"] >= _PRECO_DE_ITEM_PRONTO
        and codigo not in fora
        and _ESCUDO.search(item.get("description") or "")
    )


def efeitos(patch: Patch, manual: dict) -> dict[str, dict[str, str]]:
    """A tabela à mão, sem o que saiu da loja e com os novos dos grupos conhecidos."""
    loja = do_mapa(patch.itens)
    tabela = {
        tipo: {codigo: frase for codigo, frase in respostas.items() if codigo in loja}
        for tipo, respostas in manual["efeitos"].items()
    }
    do_grupo = _do_grupo(patch)
    for grupo, (tipo, frase) in _EFEITO_DO_GRUPO.items():
        for id_ in sorted(do_grupo.get(grupo, ())):
            item = loja.get(str(id_))
            if item and item["gold"]["total"] >= _PRECO_DE_ITEM_PRONTO:
                tabela[tipo].setdefault(str(id_), frase)
    return tabela


def corta_cura(patch: Patch) -> list[int]:
    """Todo item do mapa que corta cura, com as peças baratas: é o que conta na partida."""
    return sorted(
        int(codigo)
        for codigo, item in do_mapa(patch.itens).items()
        if _CORTA_CURA.search(item.get("description") or "")
    )


def contra_controle(patch: Patch) -> list[int]:
    """Os itens do grupo Mercúrio do jogo e os que dão Tenacidade nos atributos.

    Só os atributos: o texto de um item que dá Tenacidade a um aliado não serve para você.
    """
    loja = do_mapa(patch.itens)
    achados = {i for i in _do_grupo(patch).get(_MERCURIO, ()) if str(i) in loja}
    for codigo, item in loja.items():
        atributos = _ATRIBUTOS.search(item.get("description") or "")
        if atributos and _TENACIDADE.search(atributos.group(1)):
            achados.add(int(codigo))
    return sorted(achados)


def apelidos(patch: Patch) -> dict[str, str]:
    """Campeões cujo nome em inglês, o do OP.GG, não é nenhum dos nomes que o client usa."""
    achados = {}
    for id_, campeao in patch.campeoes.items():
        ingles = normalizar(patch.nomes_em_ingles.get(id_, ""))
        interno = normalizar(campeao["alias"])
        if ingles and ingles not in (interno, normalizar(campeao["name"])):
            achados[ingles] = interno
    return achados


def tracos(patch: Patch, manual: dict) -> dict[str, list[dict]]:
    """{campeão: o que ele tem que pesa numa morte}, na ordem da tabela à mão, que vai do que
    mais pesa ao que menos pesa. O nome na tabela é só para quem lê."""
    por_campeao = {}
    for tipo, campeoes in manual["tracos"].items():
        for id_, traco in campeoes.items():
            if int(id_) in patch.campeoes:
                sem_nome = {chave: valor for chave, valor in traco.items() if chave != "nome"}
                por_campeao.setdefault(id_, []).append({"tipo": tipo, **sem_nome})
    return dict(sorted(por_campeao.items(), key=lambda par: int(par[0])))


# "Tempo de Recarga: 20 - 8s", "Tempo de Recarga: <scaleLevel>75s – 40</scaleLevel>s" e
# "Tempo de Recarga da restauração por dano: 8s". Com dois números, vai do nível 1 ao 18.
_RECARGA_DA_RUNA = re.compile(
    r"Tempo de Recarga[^:.\d]{0,40}:\s*(\d+(?:[.,]\d+)?)\s*s?\s*(?:[-–]\s*(\d+(?:[.,]\d+)?)\s*s?)?"
)


def recarga_da_runa(texto: str) -> list[int | float]:
    """A recarga que o texto do jogo diz, em segundos. Vazia quando ele não diz nenhuma."""
    achado = _RECARGA_DA_RUNA.search(re.sub(r"<[^>]+>", " ", texto or ""))
    if not achado:
        return []
    numeros = [float(n.replace(",", ".")) for n in achado.groups() if n]
    return [int(n) if n == int(n) else n for n in numeros]


def _runas_das_habilidades(patch: Patch, manual: dict) -> dict[str, dict]:
    """As pedras angulares do jogo e as runas de mana da tabela à mão, com a recarga de cada uma."""
    papeis = dict.fromkeys(patch.angulares, "angular")
    papeis |= {int(i): "mana" for i in manual["runas_de_mana"] if int(i) in patch.runas}
    return {
        str(runa): {"papel": papel, "recarga": recarga_da_runa(patch.runas[runa]["longDesc"])}
        for runa, papel in papeis.items()
        if runa in patch.runas
    }


def habilidades(patch: Patch) -> dict:
    """Para a seleção: o recurso e o custo e a recarga de Q, W, E e R de cada campeão, e a recarga
    das pedras angulares e das runas de mana. Campeão que não dá para ler fica de fora."""
    from .campeoes import numeros

    campeoes = {}
    for id_, campeao in sorted(patch.campeoes.items()):
        try:
            campeoes[str(id_)] = numeros(patch.campeao(campeao["alias"]))
        except (SemArquivo, KeyError, TypeError, ValueError, AttributeError, IndexError):
            continue
    return campeoes


def visao(manual: dict) -> dict:
    """Os lugares de sentinela do guia de cada rota, como estão na tabela à mão, sem a explicação
    para quem a edita. Não dependem do patch, mas mudam quando a Riot mexe no mapa."""
    return {chave: valor for chave, valor in manual["visao"].items() if chave != "leia"}


def particularidades(patch: Patch, manual: dict) -> dict[str, dict]:
    """O que cada campeão tem: os números do nível 1, do arquivo do jogo, e o que as habilidades
    dele fazem, da tabela à mão. Campeão fora da tabela sai só com os números, e o que não dá
    para ler fica de fora."""
    from .campeoes import atributos

    achados = {}
    for id_, campeao in sorted(patch.campeoes.items()):
        try:
            dele = atributos(patch.campeao(campeao["alias"]))
        except (SemArquivo, KeyError, TypeError, ValueError, AttributeError, IndexError):
            continue
        if not all(valor > 0 for valor in dele.values()):  # o app descartaria o arquivo inteiro
            continue
        if a_mao := manual["particularidades"].get(str(id_)):
            dele |= {"habilidades": True}  # sem isto, vazio quer dizer "ninguém conferiu ainda"
            dele |= {nome: valor for nome, valor in a_mao.items() if nome != "nome"}
        achados[str(id_)] = dele
    return achados


def montar(patch: Patch, manual: dict) -> dict:
    return {
        "curam_muito": sorted(int(i) for i in manual["curam_muito"] if int(i) in patch.campeoes),
        "grupos": grupos(patch),
        "dao_escudo": dao_escudo(patch, manual),
        "efeitos": efeitos(patch, manual),
        "runas": {
            contra: sorted(int(i) for i in runas if int(i) in patch.runas)
            for contra, runas in manual["runas"].items()
        },
        "apelidos": apelidos(patch),
        "monstros": manual["monstros"],
        "objetivos": manual["objetivos"],
        "corta_cura": corta_cura(patch),
        "contra_controle": contra_controle(patch),
        "tracos": tracos(patch, manual),
        "visao": visao(manual),
        "habilidades": {
            "campeoes": habilidades(patch),
            "runas": _runas_das_habilidades(patch, manual),
        },
        "particularidades": particularidades(patch, manual),
    }


def _sem_numeros(texto: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>|@[^@]*@|[\d.,]+", "", texto)).strip()


def _citam_cura(patch: Patch, apelido: str) -> list[str]:
    """As habilidades cujo texto fala em curar, para ajudar quem vai conferir."""
    from .campeoes import Campeao

    campeao = Campeao(patch.campeao(apelido))
    return [
        letra or "passiva"
        for letra, nomes in campeao.letras.items()
        if any(_CURA.search(campeao.habilidades[nome].texto(patch.textos)) for nome in nomes)
    ]


def _em_ordem(patch: str) -> tuple[int, ...]:
    return tuple(int(n) for n in patch.split("."))


def proximos(depois: Patch, manual: dict) -> dict[str, str]:
    """O dia de cada patch que ainda vem: o app avisa que o replay do LoL só abre até ele."""
    agora = _em_ordem(depois.numero)
    dias = manual["calendario"]["patches"]
    faltam = sorted((p for p in dias if _em_ordem(p) > agora), key=_em_ordem)
    return {patch: dias[patch] for patch in faltam}


def _conferir_calendario(depois: Patch, manual: dict) -> list[str]:
    faltam = len(proximos(depois, manual))
    if faltam > _POUCOS_PROXIMOS:
        return []
    return [
        f"O `calendario` tem mais {faltam} patches: pôr os do ano seguinte, da página Patch "
        "Schedule da Riot. Sem o dia, o app não avisa antes de os replays pararem de abrir."
    ]


def conferir(antes: Patch, depois: Patch, manual: dict, mudancas: dict) -> list[str]:
    """O que uma pessoa precisa olhar: só o que encosta em regra escrita à mão."""
    avisos = []
    if antes.numero.split(".")[0] != depois.numero.split(".")[0]:
        avisos.append(
            "Temporada nova: conferir `monstros`, os horários de `objetivos` e os lugares de "
            "sentinela de `visao` (a Riot costuma mexer neles)."
        )
    for id_ in sorted(depois.campeoes.keys() - antes.campeoes.keys()):
        campeao = depois.campeoes[id_]
        onde = ", ".join(_citam_cura(depois, campeao["alias"])) or "nenhuma habilidade"
        avisos.append(
            f"Campeão novo: {campeao['name']} ({id_}). Cura muito? Falam em cura: {onde}. "
            "Se sim, incluir em `curam_muito`. Tem algo que pesa numa morte? Ver `tracos`. O que "
            "as habilidades dele fazem: escrever em `particularidades`."
        )
    for id_, mudou in mudancas["campeoes"].items():
        if any(fato["texto"].startswith("Cura") for fato in mudou["fatos"]):
            esta = "está" if id_ in manual["curam_muito"] else "não está"
            avisos.append(
                f"A cura de {mudou['nome']} ({id_}) mudou, e hoje ele {esta} em `curam_muito`."
            )
    avisos += _conferir_tracos(depois, manual, mudancas)
    avisos += _conferir_particularidades(antes, depois, manual)
    avisos += _conferir_itens(antes, depois, manual)
    for nome, deduzir in (("corta_cura", corta_cura), ("contra_controle", contra_controle)):
        velhos, novos = set(deduzir(antes)), set(deduzir(depois))
        if velhos != novos:
            trocas = [f"+{i}" for i in sorted(novos - velhos)]
            mudou = ", ".join(trocas + [f"-{i}" for i in sorted(velhos - novos)])
            avisos.append(f"`{nome}` mudou ({mudou}): conferir se o texto dos itens bate.")
    for runas in manual["runas"].values():
        for id_, nome in runas.items():
            velha, nova = antes.runas.get(int(id_)), depois.runas.get(int(id_))
            if nova is None:
                avisos.append(f"A runa {nome} ({id_}) saiu do jogo: rever `runas`.")
            elif velha and velha.get("longDesc") != nova.get("longDesc"):
                avisos.append(f"O texto da runa {nome} ({id_}) mudou: rever `runas`.")
    avisos += _conferir_runas_das_habilidades(antes, depois, manual)
    avisos += _conferir_calendario(depois, manual)
    return avisos


def _conferir_runas_das_habilidades(antes: Patch, depois: Patch, manual: dict) -> list[str]:
    """A recarga sai do texto da runa: texto novo ou runa nova pedem os olhos de uma pessoa."""
    avisos = []
    velhas = _runas_das_habilidades(antes, manual)
    for id_, runa in _runas_das_habilidades(depois, manual).items():
        nome = depois.runas[int(id_)].get("name", id_)
        if id_ not in velhas:
            avisos.append(
                f"Runa nova em `habilidades`: {nome} ({id_}), recarga lida {runa['recarga']}."
            )
        elif antes.runas[int(id_)].get("longDesc") != depois.runas[int(id_)].get("longDesc"):
            avisos.append(
                f"O texto da runa {nome} ({id_}) mudou: conferir a recarga lida "
                f"{runa['recarga']} em `habilidades`."
            )
    for id_, nome in manual["runas_de_mana"].items():
        if int(id_) not in depois.runas:
            avisos.append(f"A runa {nome} ({id_}) saiu do jogo: tirar de `runas_de_mana`.")
    return avisos


def _cita(texto: str, parte: str) -> bool:
    """Os fatos dizem "Dano do Q", "Outras mudanças no R", "Recarga da passiva"."""
    onde = r"(?:da|na) passiva" if parte == "P" else rf"(?:do|no) {parte}"
    return re.search(rf"\b{onde}\b", texto) is not None


def _conferir_tracos(depois: Patch, manual: dict, mudancas: dict) -> list[str]:
    avisos = []
    for tipo, campeoes in manual["tracos"].items():
        for id_, traco in campeoes.items():
            fatos = (mudancas["campeoes"].get(id_) or {}).get("fatos", ())
            if any(_cita(fato["texto"], traco["parte"]) for fato in fatos):
                onde = "A passiva" if traco["parte"] == "P" else f"O {traco['parte']}"
                avisos.append(
                    f"{onde} de {traco['nome']} ({id_}) mudou: conferir se ainda "
                    f"vale `{tipo}` em `tracos`."
                )
    return avisos


def _conferir_particularidades(antes: Patch, depois: Patch, manual: dict) -> list[str]:
    """O texto de uma habilidade mudou, sem contar os números: o que ela faz pode ser outro."""
    from .campeoes import Campeao

    avisos = []
    for id_, campeao in sorted(depois.campeoes.items()):
        if id_ not in antes.campeoes:
            continue  # campeão novo já tem o aviso dele
        try:
            textos = [
                {
                    letra: sorted(
                        _sem_numeros(lido.habilidades[nome].texto(p.textos)) for nome in nomes
                    )
                    for letra, nomes in lido.letras.items()
                }
                for p in (antes, depois)
                for lido in (Campeao(p.campeao(campeao["alias"])),)
            ]
        except (SemArquivo, KeyError, TypeError, ValueError, AttributeError, IndexError):
            avisos.append(
                f"Não deu para ler as habilidades de {campeao['name']} ({id_}): conferir a linha "
                "dele em `particularidades`."
            )
            continue
        velho, novo = textos
        mudou = [letra or "P" for letra in novo if novo[letra] != velho.get(letra)]
        if mudou:
            avisos.append(
                f"O texto do {', '.join(mudou)} de {campeao['name']} ({id_}) mudou: conferir a "
                "linha dele em `particularidades`."
            )
        elif str(id_) not in manual["particularidades"]:
            avisos.append(f"{campeao['name']} ({id_}) não está em `particularidades`.")
    return avisos


def _conferir_itens(antes: Patch, depois: Patch, manual: dict) -> list[str]:
    avisos = []
    velhos, novos = do_mapa(antes.itens), do_mapa(depois.itens)
    for codigo in sorted(novos.keys() - velhos.keys(), key=int):
        if novos[codigo]["gold"]["total"] >= _PRECO_DE_ITEM_PRONTO:
            passivas = re.findall(r"<passive>([^<]+)</passive>", novos[codigo]["description"])
            avisos.append(
                f"Item novo: {novos[codigo]['name']} ({codigo}), passivas: "
                f"{', '.join(passivas) or 'nenhuma'}. Responde a alguma situação de `efeitos`?"
            )
    tratados = {codigo: tipo for tipo, itens in manual["efeitos"].items() for codigo in itens}
    tratados |= dict.fromkeys(manual["escudo_que_nao_conta"], "escudo_que_nao_conta")
    for codigo, tipo in sorted(tratados.items()):
        nome = (velhos.get(codigo) or novos.get(codigo) or {}).get("name", "item desconhecido")
        if codigo not in novos:
            avisos.append(f"{nome} ({codigo}) não está mais na loja: tirar de `{tipo}`.")
            continue
        textos = [
            _sem_numeros(texto(codigo, p.itens_do_jogo.get(f"Items/{codigo}") or {}, p.textos))
            for p in (antes, depois)
        ]
        if textos[0] != textos[1]:
            avisos.append(f"O efeito de {nome} ({codigo}) mudou: rever a frase em `{tipo}`.")
    sabidos = set(manual["efeitos"]["cura"]) | set(manual["efeitos"]["magico"])
    sabidos |= set(manual["efeitos"]["controle"])
    for tipo, itens in efeitos(depois, manual).items():
        for codigo in itens.keys() - manual["efeitos"][tipo].keys() - sabidos:
            avisos.append(
                f"{novos[codigo]['name']} ({codigo}) entrou sozinho em `{tipo}`, pelo grupo do "
                "jogo. Escrever uma frase melhor, se for o caso."
            )
    return avisos
