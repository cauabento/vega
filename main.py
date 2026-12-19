"""Vega: assistente de voz para Windows.

Recursos:
- Rotinas: uma frase abre vários programas e faz várias coisas.
- Meus comandos: você cria a sua própria frase e o que ela faz.
- Ditado por voz: o que você fala é digitado onde o cursor estiver.
- Lembretes falados, atalhos de teclado por voz, leitura das anotações.
- Escolha de voz e velocidade, e um visual novo com menu lateral.
"""
import ctypes
import hashlib
import json
import math
import os
import queue
import random
import re
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import unicodedata
import webbrowser
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus
from urllib.request import Request, urlopen

import comtypes
import edge_tts
import pyttsx3
import speech_recognition as sr

ouvido = sr.Recognizer()
mensagens = queue.Queue()  # textos que vão aparecer na janela
NOTAS = Path.home() / "vega_anotacoes.txt"  # as mesmas anotações do Vega gratuito
DADOS_ARQ = Path.home() / "vega_dados.json"  # rotinas, comandos e ajustes de voz
TITULO = "Vega"


def caminho(arquivo):
    """Acha um arquivo embutido, tanto rodando o .py quanto dentro do .exe."""
    base = getattr(sys, "_MEIPASS", os.path.abspath("."))
    return os.path.join(base, arquivo)


# Nome do assistente e jeitos parecidos que o reconhecimento de voz pode escrever
NOME = "Vega"
CHAMADAS = re.compile(r"\b(vega|véga|veiga|bega)\b")

# Para adicionar um site: "nome que você fala": "endereço"
SITES = {
    "youtube": "https://youtube.com",
    "google": "https://google.com",
    "gmail": "https://mail.google.com",
    "instagram": "https://instagram.com",
    "facebook": "https://facebook.com",
    "whatsapp": "https://web.whatsapp.com",
    "tiktok": "https://tiktok.com",
    "twitter": "https://x.com",
    "netflix": "https://netflix.com",
    "spotify": "https://open.spotify.com",
    "twitch": "https://twitch.tv",
    "discord": "https://discord.com/app",
    "roblox": "https://roblox.com",
    "wikipedia": "https://pt.wikipedia.org",
    "amazon": "https://amazon.com.br",
    "mercado livre": "https://mercadolivre.com.br",
    "github": "https://github.com",
    "chat gpt": "https://chatgpt.com",
    "chatgpt": "https://chatgpt.com",
}

PROGRAMAS = {
    "calculadora": "calc",
    "bloco de notas": "notepad",
    "steam": "steam://open/main",
    "discord": "discord://",
    "paint": "mspaint",
    "explorador de arquivos": "explorer",
    "gerenciador de tarefas": "taskmgr",
    "configurações": "ms-settings:",
    "câmera": "microsoft.windows.camera:",
}

# Outros nomes que você pode falar para um programa instalado
APELIDOS = {"navegador": "chrome", "code": "visual studio code", "obs": "obs studio"}

PIADAS = [
    "Por que o computador foi ao médico? Porque estava com um vírus.",
    "O que o zero disse para o oito? Belo cinto!",
    "Por que o programador usa óculos? Porque não consegue ver sharp.",
]

# Códigos das teclas de mídia do Windows
MUDO, DIMINUIR, AUMENTAR = 0xAD, 0xAE, 0xAF
PROXIMA, ANTERIOR, PAUSAR = 0xB0, 0xB1, 0xB3

# Atalhos de teclado por voz: o que você diz -> teclas (Ctrl = 0x11, Alt = 0x12)
ATALHOS_VOZ = {
    "copiar": (0x11, 0x43), "colar": (0x11, 0x56), "recortar": (0x11, 0x58),
    "desfazer": (0x11, 0x5A), "refazer": (0x11, 0x59), "selecionar tudo": (0x11, 0x41),
    "salvar": (0x11, 0x53), "nova aba": (0x11, 0x54), "atualizar a página": (0x74,),
    "trocar de janela": (0x12, 0x09), "fechar janela": (0x12, 0x73),
}

NUMEROS = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "três": 3, "tres": 3, "quatro": 4, "cinco": 5,
           "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10, "quinze": 15, "vinte": 20,
           "trinta": 30, "quarenta": 40, "cinquenta": 50, "sessenta": 60}


def mostrar(texto):
    mensagens.put(texto)


# ---------------------------------------------------------------- voz
VOZES = {"Antonio (masculina)": "pt-BR-AntonioNeural",
         "Thalita (feminina)": "pt-BR-ThalitaMultilingualNeural",
         "Francisca (feminina)": "pt-BR-FranciscaNeural"}
VELOCIDADES = {"Normal": "+0%", "Ágil": "+5%", "Rápida": "+12%"}
VOZ = "pt-BR-AntonioNeural"
TOM = "+0Hz"
VELOCIDADE = "+5%"
FALA = threading.Lock()  # só uma fala por vez (resposta, lembrete, rotina)


def tocar_audio(caminho):
    """Toca um mp3 usando o próprio Windows e espera terminar."""
    mci = ctypes.windll.winmm.mciSendStringW
    if mci(f'open "{caminho}" type mpegvideo alias fala', None, 0, None) != 0:
        raise OSError("não consegui abrir o áudio")
    try:
        if mci("play fala wait", None, 0, None) != 0:
            raise OSError("não consegui tocar o áudio")
    finally:
        mci("close fala", None, 0, None)


CACHE_VOZ = Path(tempfile.gettempdir()) / "vega_voz"  # áudios já gerados ficam guardados
CACHE_VOZ.mkdir(exist_ok=True)


def gerar_audio(texto):
    """Gera o mp3 de uma frase. Se ela já foi falada antes, usa o arquivo guardado."""
    chave = hashlib.md5(f"{VOZ}|{TOM}|{VELOCIDADE}|{texto}".encode()).hexdigest()
    destino = CACHE_VOZ / f"{chave}.mp3"
    if not destino.exists():
        provisorio = CACHE_VOZ / f"{chave}.tmp"
        edge_tts.Communicate(texto, VOZ, pitch=TOM, rate=VELOCIDADE).save_sync(str(provisorio))
        os.replace(provisorio, destino)
    return destino


def aquecer_cache():
    """Gera antes as frases mais comuns, para elas saírem na hora."""
    for frase in (f"Olá, eu sou {NOME}!", "Pronto.", "Anotado.", "Cancelado.", "Até logo!",
                  "Ainda não sei fazer isso.", "Não consegui abrir isso."):
        try:
            gerar_audio(frase)
        except Exception:
            return  # sem internet: tenta de novo na hora de falar


def falar(texto):
    mostrar(f"{NOME}: " + texto)
    # Frase por frase: enquanto uma toca, a próxima já está sendo preparada
    partes = [p for p in re.split(r"(?<=[.!?])\s+", texto.strip()) if p]
    prontos = queue.Queue()

    def preparar():
        for parte in partes:
            try:
                prontos.put(gerar_audio(parte))
            except Exception as erro:
                prontos.put(erro)
                return
        prontos.put(None)

    threading.Thread(target=preparar, daemon=True).start()
    with FALA:
        try:
            while (item := prontos.get()) is not None:
                if isinstance(item, Exception):
                    raise item
                tocar_audio(str(item))
        except Exception as erro:  # sem internet ou serviço fora: usa a voz do Windows
            mostrar(f"Usando a voz do Windows: {erro}")
            voz = pyttsx3.init()
            voz.say(texto)
            voz.runAndWait()


# ---------------------------------------------------------------- dados (rotinas, comandos, ajustes)
ROTINAS_EXEMPLO = {
    "modo trabalho": ["abrir gmail", "abrir bloco de notas", "me avise em 25 minutos"],
    "modo foco": ["falar Foco ligado. Boa sessão!", "me avise em 25 minutos"],
    "bom dia": ["que dia é hoje", "que horas são", "abrir gmail"],
}
dados = {"rotinas": {}, "comandos": {}, "voz": VOZ, "velocidade": VELOCIDADE}


def salvar_dados():
    try:
        DADOS_ARQ.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as erro:
        mostrar(f"Não consegui salvar os dados: {erro}")


def carregar_dados():
    global VOZ, VELOCIDADE
    primeira_vez = not DADOS_ARQ.exists()
    try:
        lido = json.loads(DADOS_ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        lido = {}
    if not isinstance(lido, dict):
        lido = {}
    for chave in ("rotinas", "comandos"):
        valor = lido.get(chave)
        dados[chave] = valor if isinstance(valor, dict) else {}
    if primeira_vez:
        dados["rotinas"] = {nome: list(passos) for nome, passos in ROTINAS_EXEMPLO.items()}
    VOZ = dados["voz"] = lido.get("voz", VOZ)
    VELOCIDADE = dados["velocidade"] = lido.get("velocidade", VELOCIDADE)
    if primeira_vez:
        salvar_dados()


def normalizar(texto):
    """Minúsculas, sem acentos e sem pontuação, para comparar frases."""
    texto = unicodedata.normalize("NFD", texto.lower())
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", texto).split())


def achar_personalizado(comando):
    """Devolve (nome, passos, é rotina?) se o comando for uma rotina ou comando seu."""
    c = normalizar(comando)
    if not c:
        return None
    for frase, passos in dados["comandos"].items():
        if normalizar(frase) == c:
            return frase, passos, False
    sem_verbo = re.sub(r"^(iniciar|ativar|executar|rodar|comecar)\s+(a\s+|o\s+)?(rotina\s+|modo\s+)?", "", c)
    for nome, passos in dados["rotinas"].items():
        n = normalizar(nome)
        if c == n or sem_verbo == n or sem_verbo == re.sub(r"^modo\s+", "", n):
            return nome, passos, True
    return None


def rodar_passo(passo, nivel):
    """Um passo pode ser: comando da Vega, site, programa, 'falar ...', 'digitar ...' ou 'esperar N'."""
    p = passo.strip()
    baixo = p.lower()
    if not p:
        return True
    if re.match(r"https?://", baixo):
        webbrowser.open(p)
    elif re.match(r"esperar\s+\d+", baixo):
        time.sleep(min(int(re.search(r"\d+", baixo)[0]), 60))
    elif baixo.startswith("falar "):
        falar(p[6:])
    elif baixo.startswith("digitar "):
        digitar(p[8:])
    elif re.match(r'^"?([a-z]:\\|\\\\)', baixo) or os.path.exists(p.strip('"')):
        os.startfile(p.strip('"'))
    else:
        return executar(baixo, nivel)
    return True


def rodar_passos(passos, nivel=0):
    for passo in passos:
        if not rodar_passo(str(passo), nivel):
            return False
        time.sleep(0.6)  # dá tempo de um programa abrir antes do próximo passo
    return True


def rodar_em_segundo_plano(passos):
    def tarefa():
        comtypes.CoInitialize()
        try:
            rodar_passos(passos)
        except OSError:
            falar("Não consegui abrir isso.")

    threading.Thread(target=tarefa, daemon=True).start()


# ---------------------------------------------------------------- teclado e ditado
PUL = ctypes.POINTER(ctypes.c_ulong)


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort), ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong), ("dwExtraInfo", PUL)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", ctypes.c_ulong),
                ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("dwExtraInfo", PUL)]


class _ENTRADA(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("ii", _ENTRADA)]


def tecla(codigo, vezes=1):
    for _ in range(vezes):
        ctypes.windll.user32.keybd_event(codigo, 0, 0, 0)  # aperta
        ctypes.windll.user32.keybd_event(codigo, 0, 2, 0)  # solta


def atalho_windows(*codigos):
    for c in codigos:
        ctypes.windll.user32.keybd_event(c, 0, 0, 0)
    for c in reversed(codigos):
        ctypes.windll.user32.keybd_event(c, 0, 2, 0)


def digitar(texto):
    """Digita um texto (com acentos) na janela que estiver ativa."""
    for parte in re.split(r"(\n)", texto):
        if parte == "\n":
            tecla(0x0D)
        elif parte:
            bruto = parte.encode("utf-16-le")
            eventos = []
            for i in range(0, len(bruto), 2):
                unidade = int.from_bytes(bruto[i:i + 2], "little")
                for flags in (0x0004, 0x0004 | 0x0002):  # unicode: aperta e solta
                    entrada = INPUT(type=1)
                    entrada.ii.ki = KEYBDINPUT(0, unidade, flags, 0, None)
                    eventos.append(entrada)
            vetor = (INPUT * len(eventos))(*eventos)
            ctypes.windll.user32.SendInput(len(eventos), vetor, ctypes.sizeof(INPUT))


def titulo_ativo():
    user32 = ctypes.windll.user32
    titulo = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(user32.GetForegroundWindow(), titulo, 512)
    return titulo.value.lower()


def janela_de_outro_programa():
    """Teclas e ditado só fazem sentido fora da janela do próprio Vega."""
    if titulo_ativo() == TITULO.lower():
        mostrar("Clique antes na janela onde quer usar isso.")
        return False
    return True


ditado = {"ativo": False, "maiuscula": True, "historico": [], "espaco": False}
PARAR_DITADO = re.compile(r"\b(parar|terminar|encerrar|finalizar|sair do|fim do)\s+(o\s+)?(ditado|ditar)\b")
TROCAS_DITADO = [("ponto de interrogação", "?"), ("ponto de exclamação", "!"), ("ponto e vírgula", ";"),
                 ("ponto final", "."), ("dois pontos", ":"), ("interrogação", "?"), ("exclamação", "!"),
                 ("vírgula", ","), ("nova linha", "\n"), ("próxima linha", "\n"),
                 ("novo parágrafo", "\n"), ("ponto", ".")]


def formatar_ditado(frase, maiuscula):
    """Troca 'vírgula', 'ponto' etc. por sinais e cuida das letras maiúsculas."""
    texto = frase.strip()
    for dito, simbolo in TROCAS_DITADO:
        texto = re.sub(rf"\b{dito}\b", lambda _, s=simbolo: f" {s} ", texto)
    texto = re.sub(r"\s+([.,;:!?])", r"\1", texto)
    texto = re.sub(r"[ \t]*\n[ \t]*", "\n", texto)
    texto = re.sub(r" {2,}", " ", texto).strip(" ")
    saida = []
    for letra in texto:
        if maiuscula and letra.isalpha():
            letra, maiuscula = letra.upper(), False
        elif letra in ".!?\n":
            maiuscula = True
        saida.append(letra)
    return "".join(saida), maiuscula


def ditar(frase):
    if not janela_de_outro_programa():
        return
    pedido = frase.strip()
    if re.fullmatch(r"(apagar|apaga|desfazer) (isso|essa frase|a última frase|o último trecho)", pedido):
        if ditado["historico"]:
            tecla(0x08, ditado["historico"].pop())
            mostrar("Ditado: apaguei o último trecho.")
        return
    texto, ditado["maiuscula"] = formatar_ditado(pedido, ditado["maiuscula"])
    if not texto:
        return
    if texto[0] in ".,;:!?" and ditado["espaco"] and ditado["historico"]:
        tecla(0x08)  # tira o espaço que sobrou antes do sinal
        ditado["historico"][-1] -= 1
    envio = texto if texto.endswith("\n") else texto + " "
    digitar(envio)
    ditado["espaco"] = envio.endswith(" ")
    ditado["historico"] = (ditado["historico"] + [len(envio)])[-20:]
    mostrar("Ditado: " + texto.strip())


# ---------------------------------------------------------------- comandos do dia a dia
def tem(comando, *palavras):
    return any(p in comando for p in palavras)


def depois_de(comando, *verbos):
    """Se o comando começa com um dos verbos, devolve o resto da frase."""
    primeira, _, resto = comando.partition(" ")
    return resto.strip() if primeira in verbos else None


def ler_duracao(texto):
    """Acha 'cinco minutos', '2 horas', 'meia hora'... Devolve (segundos, texto) ou None."""
    if "meia hora" in texto:
        return 1800, "meia hora"
    palavras = "|".join(sorted(NUMEROS, key=len, reverse=True))
    achou = re.search(rf"\b(\d+|{palavras})\s+(minutos?|horas?|segundos?)\b", texto)
    if not achou:
        return None
    numero = int(achou[1]) if achou[1].isdigit() else NUMEROS[achou[1]]
    unidade = achou[2]
    fator = 3600 if unidade.startswith("hora") else 60 if unidade.startswith("min") else 1
    if numero <= 0:
        return None
    return numero * fator, f"{numero} {unidade}"


def avisar_lembrete(texto):
    comtypes.CoInitialize()
    ctypes.windll.user32.MessageBeep(0x30)
    falar(f"Lembrete: {texto}")


def pesquisar(termo):
    base = "https://www.google.com/search?q="
    if termo.endswith(" no youtube"):
        termo = termo.removesuffix(" no youtube")
        base = "https://www.youtube.com/results?search_query="
    termo = termo.removesuffix(" no google")
    falar(f"Pesquisando {termo}")
    ABERTOS[termo] = True
    webbrowser.open(base + quote_plus(termo))


ABERTOS = {}  # o que o assistente abriu: nome -> é site?
NAVEGADORES = r"\s*[-—]\s*(google chrome|mozilla firefox|microsoft\W*edge|opera|brave)$"


def janelas():
    """Lista as janelas visíveis: (número da janela, título)."""
    user32 = ctypes.windll.user32
    lista = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def ver(janela, _):
        titulo = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(ctypes.c_void_p(janela), titulo, 512)
        if user32.IsWindowVisible(ctypes.c_void_p(janela)) and titulo.value:
            lista.append((janela, titulo.value.lower()))
        return True

    user32.EnumWindows(ver, 0)
    return lista


def fechar(nome, site):
    user32 = ctypes.windll.user32
    padrao = r"\b" + r"\s*".join(map(re.escape, nome.split())) + r"\b"
    fechou = False
    for janela, titulo in janelas():
        navegador = re.search(NAVEGADORES, titulo)
        pagina = re.sub(NAVEGADORES, "", titulo)
        if titulo == TITULO.lower():
            continue
        if site and navegador and re.search(padrao, pagina):
            user32.SetForegroundWindow(ctypes.c_void_p(janela))
            time.sleep(0.4)
            if user32.GetForegroundWindow() == janela:  # só se a janela veio para a frente
                atalho_windows(0x11, 0x57)  # Ctrl + W fecha a aba
                fechou = True
        elif not site and re.search(padrao, titulo if nome in ("chrome", "firefox", "edge", "opera", "brave") else ("" if navegador else titulo)):
            user32.PostMessageW(ctypes.c_void_p(janela), 0x0010, 0, 0)  # pede para fechar
            fechou = True
    return fechou


def comando_fechar(comando):
    nome = re.sub(r"^(fechar|feche|fecha)\s+((o|a)\s+)?", "", comando)
    if nome == "tudo":
        for item, site in list(ABERTOS.items()):
            if fechar(item, site):
                del ABERTOS[item]
        falar("Alguns itens não consegui fechar." if ABERTOS else "Pronto.")
    elif nome == "aba":
        falar("Clique na aba e diga fechar o nome do site.")
    else:
        nome = APELIDOS.get(nome, nome)
        if fechar(nome, nome in SITES or ABERTOS.get(nome, False)):
            ABERTOS.pop(nome, None)
            falar(f"Fechando {nome}")
        else:
            falar(f"Não encontrei {nome} para fechar.")


def abrir_instalado(pedido):
    """Procura o programa no Menu Iniciar deste computador (Chrome, Word etc.)."""
    nome = re.sub(r"^(abrir|abra|abre)\s+((o|a)\s+)?", "", pedido)
    if nome == pedido or not nome:
        return False
    nome = APELIDOS.get(nome, nome)
    atalhos = []
    for variavel in ("APPDATA", "PROGRAMDATA"):
        pasta = Path(os.environ.get(variavel, "")) / "Microsoft/Windows/Start Menu/Programs"
        atalhos += pasta.rglob("*.lnk")
    achados = [a for a in atalhos
               if re.search(rf"\b{re.escape(nome)}\b", a.stem.lower())
               and not a.stem.lower().startswith(("uninstall", "desinstalar"))]
    if not achados:
        return False
    falar(f"Abrindo {nome}")
    ABERTOS[nome] = False
    os.startfile(min(achados, key=lambda a: len(a.stem)))  # o nome mais parecido
    return True


def fim_do_timer():
    mostrar(f"{NOME}: O tempo acabou!")
    for _ in range(4):
        ctypes.windll.user32.MessageBeep(0x30)
        time.sleep(0.7)


pendente = None  # (ação, hora do pedido) esperando confirmação


def calcular(conta):
    achou = re.fullmatch(
        r"(-?\d+(?:,\d+)?)\s*(mais|\+|menos|-|vezes|x|\*|dividido por|/|÷)\s*(-?\d+(?:,\d+)?)",
        conta.strip(" ?"))
    if not achou:
        falar("Só sei fazer contas com dois números.")
        return
    a, op, b = achou.groups()
    a, b = float(a.replace(",", ".")), float(b.replace(",", "."))
    if op in ("mais", "+"):
        r = a + b
    elif op in ("menos", "-"):
        r = a - b
    elif op in ("vezes", "x", "*"):
        r = a * b
    elif b == 0:
        falar("Não dá para dividir por zero.")
        return
    else:
        r = a / b
    texto = f"{r:.4f}".rstrip("0").rstrip(".").replace(".", ",")
    falar(f"O resultado é {texto}")


def baixar(url):
    pedido = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(pedido, timeout=10) as resposta:
        return resposta.read().decode("utf-8")


def previsao(cidade):
    try:
        busca = json.loads(baixar("https://geocoding-api.open-meteo.com/v1/search?count=1&language=pt&name=" + quote_plus(cidade)))
        if not busca.get("results"):
            falar(f"Não encontrei a cidade {cidade}.")
            return
        local = busca["results"][0]
        info = json.loads(baixar(
            "https://api.open-meteo.com/v1/forecast?timezone=auto&forecast_days=1"
            f"&latitude={local['latitude']}&longitude={local['longitude']}"
            "&current=temperature_2m&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max"))
        dia = info["daily"]
        falar(f"Em {local['name']} faz {info['current']['temperature_2m']:.0f} graus. "
              f"Hoje, mínima de {dia['temperature_2m_min'][0]:.0f}, máxima de {dia['temperature_2m_max'][0]:.0f} "
              f"e {dia['precipitation_probability_max'][0]} por cento de chance de chuva.")
    except (OSError, ValueError, KeyError, TypeError):
        falar("Não consegui ver a previsão agora.")


def tocar(musica):
    falar(f"Tocando {musica}")
    url = "https://www.youtube.com/results?search_query=" + quote_plus(musica)
    try:
        video = re.search(r'"videoId":"([\w-]{11})"', baixar(url))
        if video:  # abre o primeiro vídeo encontrado
            url = "https://www.youtube.com/watch?v=" + video[1]
    except OSError:
        pass  # se falhar, abre só a pesquisa
    webbrowser.open(url)
    ABERTOS[musica] = True


def energia(comando):
    """Desligar ou reiniciar o PC, sempre com confirmação. True se tratou o comando."""
    global pendente
    if comando.startswith("cancelar"):
        pendente = None
        subprocess.run(["shutdown", "/a"], creationflags=0x08000000)
        falar("Cancelado.")
        return True
    if comando.startswith("confirmar"):
        if pendente and time.time() - pendente[1] < 30:
            falar("O computador vai fazer isso em 15 segundos. Diga cancelar para parar.")
            subprocess.run(["shutdown", pendente[0], "/t", "15"], creationflags=0x08000000)
        else:
            falar("Não há nada para confirmar.")
        pendente = None
        return True
    pedido = re.match(r"(desligar|desligue|reiniciar|reinicie) (o )?(computador|pc)", comando)
    if not pedido:
        return False
    pendente = ("/r" if pedido[1].startswith("rein") else "/s", time.time())
    falar(f"Tem certeza? Salve seus arquivos e diga {NOME}, confirmar. Ou {NOME}, cancelar.")
    return True


def executar(comando, nivel=0):
    """Faz o que foi pedido. Devolve False para desligar."""
    if nivel > 3:
        falar("Tem rotina chamando rotina demais.")
        return True
    achado = achar_personalizado(comando)
    if achado:
        nome, passos, rotina = achado
        if rotina:
            falar(f"Iniciando {nome}")
        return rodar_passos(passos, nivel + 1)

    limpo = comando.strip(" .")
    nota = depois_de(comando, "anotar", "anote", "anota")
    busca = depois_de(comando, "pesquisar", "pesquise", "pesquisa")

    musica = depois_de(comando, "tocar", "toque", "toca")
    if musica:
        musica = re.sub(r"^(a )?música ?", "", musica)
    conta = re.match(r"(quanto é|quanto e|calcular|calcule)\s+(.+)", comando)
    tempo = re.search(r"(?:previsão|previsão do tempo|tempo) (?:em|de|para) (.+)", comando)
    lembrete = re.match(r"me lembr[ae] (?:de |para |que )?(.+)\s+em\s+(.+)", comando)

    if not nota and not busca and energia(comando):
        pass
    elif re.fullmatch(r"(iniciar |começar |ativar )?(o )?(ditado|ditar)( por voz)?", limpo):
        falar("Ditado ligado. Clique onde quer escrever e fale. Diga parar ditado para sair.")
        ditado.update(ativo=True, maiuscula=True, historico=[], espaco=False)
    elif tem(comando, "minhas rotinas", "listar rotinas", "quais rotinas"):
        nomes = sorted(dados["rotinas"])
        falar("Suas rotinas são: " + ", ".join(nomes) + "." if nomes else "Você ainda não criou rotinas.")
    elif lembrete:
        duracao = ler_duracao(lembrete[2])
        if duracao:
            threading.Timer(duracao[0], avisar_lembrete, args=(lembrete[1],)).start()
            falar(f"Combinado, aviso em {duracao[1]}.")
        else:
            falar("Diga em quanto tempo, por exemplo: me lembre de ligar em 10 minutos.")
    elif conta:
        calcular(conta[2])
    elif musica:
        tocar(musica)
    elif tempo and not tempo[1].endswith(("minuto", "minutos")):
        previsao(tempo[1])
    elif nota:
        with open(NOTAS, "a", encoding="utf-8") as arquivo:
            arquivo.write(f"{datetime.now():%d/%m/%Y %H:%M} - {nota}\n")
        falar("Anotado.")
    elif tem(comando, "ler anotações", "ler minhas anotações", "ler as anotações"):
        linhas = NOTAS.read_text(encoding="utf-8").splitlines()[-3:] if NOTAS.exists() else []
        if linhas:
            falar("Suas últimas anotações. " + ". ".join(l.split(" - ", 1)[-1] for l in linhas))
        else:
            falar("Você ainda não tem anotações.")
    elif busca:
        pesquisar(busca)
    elif limpo in ATALHOS_VOZ:
        if janela_de_outro_programa():
            atalho_windows(*ATALHOS_VOZ[limpo])
    elif limpo in ("minimizar janela", "minimizar a janela", "maximizar janela", "maximizar a janela"):
        if janela_de_outro_programa():
            ctypes.windll.user32.ShowWindow(ctypes.windll.user32.GetForegroundWindow(),
                                            6 if limpo.startswith("min") else 3)
    elif comando.split()[0] in ("fechar", "feche", "fecha"):
        comando_fechar(comando)
    elif "desligar" in comando:
        falar("Até logo!")
        return False
    elif tem(comando, "timer", "me avise", "cronômetro") and ler_duracao(comando):
        segundos, descricao = ler_duracao(comando)
        threading.Timer(segundos, fim_do_timer).start()
        falar(f"Timer de {descricao} iniciado.")
    elif tem(comando, "timer", "me avise", "cronômetro"):
        falar("Não entendi o tempo.")
    elif tem(comando, "captura de tela", "tirar print", "tira um print"):
        atalho_windows(0x5B, 0x2C)  # Windows + Print Screen
        falar("Tela capturada.")
    elif "área de trabalho" in comando:
        atalho_windows(0x5B, 0x44)  # Windows + D
    elif tem(comando, "bloquear o computador", "bloquear a tela", "bloquear o pc"):
        ctypes.windll.user32.LockWorkStation()
    elif "piada" in comando:
        falar(random.choice(PIADAS))
    elif "horas" in comando:
        falar(f"Agora são {datetime.now():%H:%M}")
    elif tem(comando, "que dia", "a data"):
        falar(f"Hoje é {datetime.now():%d/%m/%Y}")
    elif "volume" in comando and tem(comando, "aument"):
        tecla(AUMENTAR, 5)
    elif "volume" in comando and tem(comando, "diminu", "abaix"):
        tecla(DIMINUIR, 5)
    elif tem(comando, "mudo", "silenciar"):
        tecla(MUDO)
    elif tem(comando, "próxima", "passar música", "passar a música"):
        tecla(PROXIMA)
    elif tem(comando, "anterior", "voltar música", "voltar a música"):
        tecla(ANTERIOR)
    elif tem(comando, "pausar", "pausa", "continuar", "tocar música"):
        tecla(PAUSAR)
    elif "anotações" in comando and NOTAS.exists():
        os.startfile(NOTAS)
    else:
        for nome, destino in PROGRAMAS.items():
            if nome in comando:
                falar(f"Abrindo {nome}")
                os.startfile(destino)
                ABERTOS[nome] = False
                return True
        if abrir_instalado(comando):
            return True
        for nome, endereco in SITES.items():
            if nome in comando:
                falar(f"Abrindo {nome}")
                webbrowser.open(endereco)
                ABERTOS[nome] = True
                return True
        falar("Ainda não sei fazer isso.")
    return True


def assistente():
    comtypes.CoInitialize()  # necessário para a voz funcionar junto com a janela
    try:
        with sr.Microphone() as microfone:
            ouvido.adjust_for_ambient_noise(microfone, duration=1)
            falar(f"Olá, eu sou {NOME}!")
            ativo = True
            while ativo:
                mostrar("Ouvindo...")
                audio = ouvido.listen(microfone, phrase_time_limit=10)
                try:
                    frase = ouvido.recognize_google(audio, language="pt-BR").lower()
                except sr.UnknownValueError:
                    continue
                except sr.RequestError:
                    mostrar("Sem conexão. Verifique a internet.")
                    continue
                if ditado["ativo"]:  # no ditado não precisa dizer o nome
                    if PARAR_DITADO.search(frase):
                        ditado["ativo"] = False
                        falar("Ditado encerrado.")
                    else:
                        ditar(frase)
                    continue
                mostrar("Você: " + frase)
                chamada = CHAMADAS.search(frase)
                if not chamada:
                    continue
                comando = frase[chamada.end():].strip(" ,")
                if comando:
                    try:
                        ativo = executar(comando)
                    except OSError:
                        falar("Não consegui abrir isso.")
        mostrar(None)  # avisa a janela para fechar
    except Exception as erro:
        mostrar(f"Erro: {erro}")


# ---------------------------------------------------------------- visual
FUNDO, LATERAL, PAINEL, PAINEL2, LINHA = "#0c1326", "#080e1d", "#141d38", "#1c2850", "#2a3868"
TEXTO, APAGADO, OURO, CIANO = "#e8efff", "#8794b8", "#ffc46b", "#4fd8ff"

COMANDOS_PRO = {
    "ditado": [("ditar", "Escreve o que você falar, onde o cursor estiver"),
                    ("vírgula, ponto, nova linha", "Pontuação falada"),
                    ("apagar isso", "Apaga o último trecho"),
                    ("parar ditado", "Encerra o ditado")],
    "rotinas e comandos seus": [("modo trabalho", "Roda uma rotina sua (crie em Rotinas)"),
                                     ("iniciar rotina bom dia", "Outro jeito de chamar uma rotina"),
                                     ("minhas rotinas", "Lista as rotinas"),
                                     ("sua própria frase", "Roda um comando criado em Meus comandos")],
    "lembretes e atalhos": [("me lembre de ligar em 10 minutos", "Avisa falando"),
                                 ("copiar, colar, desfazer, salvar", "Atalhos do teclado"),
                                 ("trocar de janela", "Faz Alt + Tab"),
                                 ("minimizar / maximizar janela", "Controla a janela ativa"),
                                 ("ler minhas anotações", "Lê as últimas anotações")],
}
COMANDOS = {
    "Abrir e fechar": [("abrir o YouTube", "Abre um site"), ("abrir a calculadora", "Abre um programa"),
                       ("fechar a calculadora", "Fecha um item"), ("fechar tudo", "Fecha o que o assistente abriu")],
    "Internet": [("pesquisar receita de bolo", "Pesquisa no Google"), ("pesquisar gatos no YouTube", "Pesquisa no YouTube"),
                 ("tocar + nome da música", "Toca no YouTube"), ("previsão do tempo em Recife", "Tempo de uma cidade")],
    "Som e música": [("aumentar o volume", "Volume mais alto"), ("diminuir o volume", "Volume mais baixo"),
                     ("mudo", "Liga ou desliga o som"), ("pausar / continuar", "Controla a música"),
                     ("próxima música", "Avança a faixa"), ("música anterior", "Volta a faixa")],
    "Ajudante": [("que horas são", "Diz as horas"), ("que dia é hoje", "Diz a data"),
                 ("quanto é 25 vezes 4", "Faz contas"), ("anotar comprar pão", "Salva uma anotação"),
                 ("abrir anotações", "Mostra as anotações"), ("me avise em 5 minutos", "Cria um timer"),
                 ("contar uma piada", "Conta uma piada")],
    "Computador": [("tirar print", "Captura a tela"), ("mostrar a área de trabalho", "Minimiza as janelas"),
                   ("bloquear o computador", "Bloqueia a tela"), ("desligar o computador", "Pede confirmação"),
                   ("reiniciar o computador", "Pede confirmação"), ("confirmar / cancelar", "Responde ao pedido"),
                   ("desligar", "Fecha só o assistente")],
}


def misturar(a, b, t):
    """Cor entre a e b (t = 0 dá a, t = 1 dá b)."""
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(ca, cb))


class Botao(tk.Canvas):
    """Botão arredondado. 'destaque' é o botão principal; 'plano' é o do menu lateral."""

    def __init__(self, pai, texto, acao, largura=150, altura=40, destaque=False, plano=False, esquerda=False):
        super().__init__(pai, width=largura, height=altura, bg=pai["bg"],
                         highlightthickness=0, cursor="hand2")
        self.texto, self.acao = texto, acao
        self.ativo, self.mouse = False, False
        self.destaque, self.plano, self.esquerda = destaque, plano, esquerda
        self.bind("<Button-1>", lambda e: self.acao())
        self.bind("<Enter>", lambda e: self.passar(True))
        self.bind("<Leave>", lambda e: self.passar(False))
        self.bind("<Configure>", lambda e: self.pintar())

    def passar(self, dentro):
        self.mouse = dentro
        self.pintar()

    def pintar(self):
        self.delete("all")
        w = self.winfo_width() if self.winfo_width() > 1 else int(self["width"])
        h, r = int(self["height"]), 12
        if self.ativo or self.destaque:
            cor = "#ffd58f" if self.mouse and not self.ativo else OURO
            letra = FUNDO
        else:
            cor = (PAINEL if self.plano else LINHA) if self.mouse else (LATERAL if self.plano else PAINEL2)
            letra = TEXTO
        pontos = [r, 0, r, 0, w-r, 0, w-r, 0, w, 0, w, r, w, r, w, h-r, w, h-r, w, h,
                  w-r, h, w-r, h, r, h, r, h, 0, h, 0, h-r, 0, h-r, 0, r, 0, r, 0, 0]
        self.create_polygon(pontos, smooth=True, fill=cor)
        fonte = ("Segoe UI Semibold", 10)
        if self.esquerda:
            self.create_text(18, h / 2, anchor="w", text=self.texto, font=fonte, fill=letra)
        else:
            self.create_text(w / 2, h / 2, text=self.texto, font=fonte, fill=letra)


def barra_escura(janela):
    """Deixa a barra de título escura no Windows 10 e 11."""
    janela.update_idletasks()
    numero = ctypes.windll.user32.GetParent(janela.winfo_id())
    valor = ctypes.c_int(1)
    ctypes.windll.dwmapi.DwmSetWindowAttribute(
        ctypes.c_void_p(numero), 20, ctypes.byref(valor), ctypes.sizeof(valor))


def campo(pai, **extra):
    return tk.Entry(pai, font=("Segoe UI", 11), fg=TEXTO, bg=PAINEL2, insertbackground=OURO,
                    relief="flat", highlightthickness=1, highlightbackground=LINHA,
                    highlightcolor=OURO, **extra)


def titulo_da_pagina(pai, titulo, descricao):
    tk.Label(pai, text=titulo, font=("Segoe UI Light", 24), fg=TEXTO, bg=FUNDO).pack(anchor="w", padx=28, pady=(22, 0))
    tk.Label(pai, text=descricao, font=("Segoe UI", 10), fg=APAGADO, bg=FUNDO, justify="left",
             wraplength=680).pack(anchor="w", padx=28, pady=(2, 14))


def pagina_gerenciador(pai, titulo, descricao, chave, rotulo):
    """Tela de lista + editor, usada para Rotinas e para Meus comandos."""
    titulo_da_pagina(pai, titulo, descricao)
    meio = tk.Frame(pai, bg=FUNDO)
    meio.pack(fill="both", expand=True, padx=28, pady=(0, 22))
    esquerda = tk.Frame(meio, bg=FUNDO)
    esquerda.pack(side="left", fill="y", padx=(0, 18))
    lista = tk.Listbox(esquerda, width=24, font=("Segoe UI", 11), bg=PAINEL, fg=TEXTO,
                       selectbackground=OURO, selectforeground=FUNDO, relief="flat", borderwidth=0,
                       highlightthickness=0, activestyle="none", exportselection=False)
    direita = tk.Frame(meio, bg=FUNDO)
    direita.pack(side="left", fill="both", expand=True)
    tk.Label(direita, text=rotulo, font=("Segoe UI Semibold", 10), fg=APAGADO, bg=FUNDO).pack(anchor="w")
    campo_nome = campo(direita)
    campo_nome.pack(fill="x", ipady=7, pady=(4, 12))
    tk.Label(direita, text="Passos (um por linha)", font=("Segoe UI Semibold", 10), fg=APAGADO,
             bg=FUNDO).pack(anchor="w")
    campo_passos = tk.Text(direita, height=9, font=("Segoe UI", 11), fg=TEXTO, bg=PAINEL2,
                           insertbackground=OURO, relief="flat", highlightthickness=1,
                           highlightbackground=LINHA, highlightcolor=OURO, padx=8, pady=8)
    campo_passos.pack(fill="both", expand=True, pady=(4, 8))
    tk.Label(direita, justify="left", wraplength=560, font=("Segoe UI", 9), fg=APAGADO, bg=FUNDO,
             text="Cada linha é um passo: um comando da Vega (abrir youtube, tocar rock), um endereço "
                  "de site, o caminho de um programa, falar texto, digitar texto ou esperar 5 (segundos)."
             ).pack(anchor="w")
    aviso = tk.Label(direita, text="", font=("Segoe UI", 10), fg=OURO, bg=FUNDO)
    aviso.pack(anchor="w", pady=(8, 0))

    def atualizar(selecionar=None):
        lista.delete(0, "end")
        nomes = sorted(dados[chave])
        for nome in nomes:
            lista.insert("end", nome)
        if selecionar in nomes:
            lista.selection_set(nomes.index(selecionar))

    def escolher(_=None):
        sel = lista.curselection()
        if sel:
            nome = lista.get(sel[0])
            campo_nome.delete(0, "end")
            campo_nome.insert(0, nome)
            campo_passos.delete("1.0", "end")
            campo_passos.insert("1.0", "\n".join(map(str, dados[chave][nome])))
            aviso.config(text="")

    def ler_passos():
        return [l.strip() for l in campo_passos.get("1.0", "end").splitlines() if l.strip()]

    def novo():
        lista.selection_clear(0, "end")
        campo_nome.delete(0, "end")
        campo_passos.delete("1.0", "end")
        aviso.config(text="")
        campo_nome.focus_set()

    def salvar():
        nome, passos = campo_nome.get().strip().lower(), ler_passos()
        if not nome or not passos:
            aviso.config(text="Preencha o nome e pelo menos um passo.")
            return
        sel = lista.curselection()
        if sel and lista.get(sel[0]) != nome:  # renomeou: tira o nome antigo
            dados[chave].pop(lista.get(sel[0]), None)
        dados[chave][nome] = passos
        salvar_dados()
        atualizar(nome)
        aviso.config(text=f'Salvo. Diga "{NOME}, {nome}" para usar.')

    def testar():
        passos = ler_passos()
        if passos:
            rodar_em_segundo_plano(passos)

    def excluir():
        nome = campo_nome.get().strip().lower()
        if dados[chave].pop(nome, None) is not None:
            salvar_dados()
            novo()
            atualizar()
            aviso.config(text="Excluído.")

    lista.bind("<<ListboxSelect>>", escolher)
    lista.pack(fill="y", expand=True)
    Botao(esquerda, "+ Novo", novo, largura=190).pack(pady=(10, 0))
    botoes = tk.Frame(direita, bg=FUNDO)
    botoes.pack(anchor="w", pady=(8, 0))
    Botao(botoes, "Salvar", salvar, largura=110, destaque=True).pack(side="left", padx=(0, 8))
    Botao(botoes, "Testar", testar, largura=110).pack(side="left", padx=(0, 8))
    Botao(botoes, "Excluir", excluir, largura=110).pack(side="left")
    atualizar()


# assunto: (explicação, [(o que dizer, o que acontece)])
ASSUNTOS = {
    "Abrir e fechar": ('Comece sempre com "Vega".', [
        ("Vega, abrir o YouTube", "Abre um site"),
        ("Vega, abrir a calculadora", "Abre um programa"),
        ("Vega, fechar a calculadora", "Fecha o que você disser"),
        ("Vega, fechar tudo", "Fecha o que a Vega abriu")]),
    "Internet": ('Comece sempre com "Vega".', [
        ("Vega, pesquisar receita de bolo", "Procura no Google"),
        ("Vega, pesquisar gatos no YouTube", "Procura no YouTube"),
        ("Vega, tocar rock", "Toca no YouTube"),
        ("Vega, previsão do tempo em Recife", "Diz o tempo na cidade")]),
    "Som": ('Comece sempre com "Vega".', [
        ("Vega, aumentar o volume", "Deixa mais alto"),
        ("Vega, diminuir o volume", "Deixa mais baixo"),
        ("Vega, mudo", "Tira ou volta o som"),
        ("Vega, pausar", "Pausa ou continua"),
        ("Vega, próxima música", "Passa a música"),
        ("Vega, música anterior", "Volta a música")]),
    "Ditado": ('Diga "Vega, ditar" e clique onde quer escrever. Depois fale sem dizer "Vega".', [
        ("Vega, ditar", "Começa a escrever o que você fala"),
        ("vírgula  /  ponto", "Coloca a pontuação"),
        ("nova linha", "Pula de linha"),
        ("apagar isso", "Apaga o último trecho"),
        ("parar ditado", "Termina")]),
    "Lembretes e notas": ('Comece sempre com "Vega".', [
        ("Vega, me lembre de ligar em 10 minutos", "Avisa falando"),
        ("Vega, me avise em 5 minutos", "Toca um alarme"),
        ("Vega, anotar comprar pão", "Guarda uma anotação"),
        ("Vega, ler minhas anotações", "Lê as três últimas"),
        ("Vega, abrir anotações", "Mostra o arquivo")]),
    "Perguntas": ('Comece sempre com "Vega".', [
        ("Vega, que horas são", "Diz as horas"),
        ("Vega, que dia é hoje", "Diz a data"),
        ("Vega, quanto é 25 vezes 4", "Faz a conta"),
        ("Vega, contar uma piada", "Conta uma piada")]),
    "Teclado e janelas": ("Clique antes na janela onde quer usar.", [
        ("Vega, copiar  /  colar", "Copia ou cola"),
        ("Vega, desfazer  /  salvar", "Desfaz ou salva"),
        ("Vega, trocar de janela", "Vai para outra janela"),
        ("Vega, minimizar janela", "Esconde a janela"),
        ("Vega, maximizar janela", "Aumenta a janela"),
        ("Vega, tirar print", "Captura a tela")]),
    "Computador": ('Comece sempre com "Vega".', [
        ("Vega, mostrar a área de trabalho", "Esconde as janelas"),
        ("Vega, bloquear o computador", "Bloqueia a tela"),
        ("Vega, desligar o computador", "Pede para confirmar"),
        ("Vega, reiniciar o computador", "Pede para confirmar"),
        ("Vega, confirmar  /  cancelar", "Responde ao pedido"),
        ("Vega, desligar", "Fecha só a Vega")]),
    "Suas rotinas": ("Crie nas telas Rotinas e Meus comandos.", [
        ("Vega, modo trabalho", "Faz várias coisas de uma vez"),
        ("Vega, minhas rotinas", "Diz quais você tem")]),
}


def pagina_ajuda(pai):
    tk.Label(pai, text="O que você quer fazer?", font=("Segoe UI Light", 24),
             fg=TEXTO, bg=FUNDO).pack(anchor="w", padx=28, pady=(22, 12))
    grade = tk.Frame(pai, bg=FUNDO)
    grade.pack(fill="x", padx=24)
    lista = tk.Frame(pai, bg=FUNDO)
    botoes = {}

    def mostrar_assunto(nome):
        for outro, botao in botoes.items():
            botao.config(bg=OURO if outro == nome else PAINEL2,
                         fg=FUNDO if outro == nome else TEXTO)
        for item in lista.winfo_children():
            item.destroy()
        explicacao, comandos = ASSUNTOS[nome]
        tk.Label(lista, text=explicacao, font=("Segoe UI", 10), fg=OURO, bg=FUNDO,
                 wraplength=700, justify="left").pack(anchor="w", pady=(0, 8))
        for frase, efeito in comandos:
            linha = tk.Frame(lista, bg=PAINEL)
            linha.pack(fill="x", pady=2)
            tk.Label(linha, text=frase, font=("Segoe UI Semibold", 11), fg=TEXTO,
                     bg=PAINEL).pack(side="left", padx=14, pady=7)
            tk.Label(linha, text=efeito, font=("Segoe UI", 10), fg=APAGADO,
                     bg=PAINEL).pack(side="right", padx=14)

    for i, nome in enumerate(ASSUNTOS):
        botoes[nome] = tk.Button(grade, text=nome, font=("Segoe UI Semibold", 10), relief="flat",
                                 borderwidth=0, cursor="hand2", pady=7,
                                 command=lambda n=nome: mostrar_assunto(n))
        botoes[nome].grid(row=i // 3, column=i % 3, sticky="ew", padx=4, pady=4)
    for coluna in range(3):
        grade.columnconfigure(coluna, weight=1, uniform="assunto")
    lista.pack(fill="both", expand=True, padx=28, pady=(14, 16))
    mostrar_assunto("Abrir e fechar")


def trocar_voz(valor):
    global VOZ
    VOZ = dados["voz"] = valor
    salvar_dados()
    amostra_de_voz()


def trocar_velocidade(valor):
    global VELOCIDADE
    VELOCIDADE = dados["velocidade"] = valor
    salvar_dados()
    amostra_de_voz()


def amostra_de_voz():
    def tarefa():
        comtypes.CoInitialize()
        falar("Assim que eu falo agora.")

    threading.Thread(target=tarefa, daemon=True).start()


def grupo_de_botoes(pai, opcoes, chave, ao_mudar):
    linha = tk.Frame(pai, bg=FUNDO)
    linha.pack(anchor="w", padx=28, pady=(6, 20))
    botoes = {}

    def escolher(rotulo):
        for outro, botao in botoes.items():
            botao.ativo = outro == rotulo
            botao.pintar()
        ao_mudar(opcoes[rotulo])

    for rotulo, valor in opcoes.items():
        botoes[rotulo] = Botao(linha, rotulo, lambda r=rotulo: escolher(r), largura=170)
        botoes[rotulo].ativo = dados[chave] == valor
        botoes[rotulo].pack(side="left", padx=(0, 8))


def pagina_ajustes(pai):
    titulo_da_pagina(pai, "Ajustes", "A escolha vale na hora e fica salva para a próxima vez.")
    tk.Label(pai, text="Voz", font=("Segoe UI Semibold", 11), fg=APAGADO, bg=FUNDO).pack(anchor="w", padx=28)
    grupo_de_botoes(pai, VOZES, "voz", trocar_voz)
    tk.Label(pai, text="Velocidade", font=("Segoe UI Semibold", 11), fg=APAGADO, bg=FUNDO).pack(anchor="w", padx=28)
    grupo_de_botoes(pai, VELOCIDADES, "velocidade", trocar_velocidade)
    tk.Label(pai, text=f"Rotinas, comandos e ajustes ficam em:\n{DADOS_ARQ}", font=("Segoe UI", 10),
             fg=APAGADO, bg=FUNDO, justify="left", wraplength=680).pack(anchor="w", padx=28, pady=(10, 0))


def abrir_janela():
    janela = tk.Tk()
    janela.title(TITULO)
    try:
        janela.iconbitmap(default=caminho("vega.ico"))  # ícone da janela (vale para todas)
    except tk.TclError:
        pass
    janela.geometry("1000x680")
    janela.minsize(880, 600)
    janela.configure(bg=FUNDO)

    lateral = tk.Frame(janela, bg=LATERAL, width=204)
    lateral.pack(side="left", fill="y")
    lateral.pack_propagate(False)
    corpo = tk.Frame(janela, bg=FUNDO)
    corpo.pack(side="right", fill="both", expand=True)

    marca = tk.Canvas(lateral, width=204, height=76, bg=LATERAL, highlightthickness=0)
    marca.pack()
    marca.create_text(22, 40, text=NOME, anchor="w", font=("Segoe UI Light", 28), fill=TEXTO)

    paginas, menu = {}, {}

    def ir(nome):
        paginas[nome].tkraise()
        for outro, botao in menu.items():
            botao.ativo = outro == nome
            botao.pintar()

    for nome in ("Conversa", "Rotinas", "Meus comandos", "Comandos da Vega", "Ajustes"):
        quadro = tk.Frame(corpo, bg=FUNDO)
        quadro.place(relx=0, rely=0, relwidth=1, relheight=1)
        paginas[nome] = quadro
        menu[nome] = Botao(lateral, nome, lambda n=nome: ir(n), largura=176, altura=42, plano=True, esquerda=True)
        menu[nome].pack(pady=3, padx=14)

    aviso_ditado = tk.Label(lateral, text="", font=("Segoe UI Semibold", 10), fg=OURO, bg=LATERAL)
    aviso_ditado.pack(side="bottom", pady=18)

    pagina_gerenciador(paginas["Rotinas"], "Rotinas",
                       f'Várias ações com uma frase só. Diga "{NOME}, modo trabalho" ou "{NOME}, iniciar rotina bom dia".',
                       "rotinas", "Nome da rotina")
    pagina_gerenciador(paginas["Meus comandos"], "Meus comandos",
                       f'Crie a sua frase. Quando você disser "{NOME}" e a frase, ele faz os passos.',
                       "comandos", "Quando eu disser")
    pagina_ajuda(paginas["Comandos da Vega"])
    pagina_ajustes(paginas["Ajustes"])

    # ----- página da conversa
    p = paginas["Conversa"]
    status = tk.Label(p, text="Iniciando...", font=("Segoe UI Semibold", 15), fg=APAGADO, bg=FUNDO)
    status.pack(pady=(22, 0))
    tk.Label(p, text=f'Diga "{NOME}" e o que você precisa, ou digite abaixo.', font=("Segoe UI", 10),
             fg=APAGADO, bg=FUNDO).pack()
    orbe = tk.Canvas(p, height=190, bg=FUNDO, highlightthickness=0)
    orbe.pack(fill="x", padx=24)
    rodape = tk.Frame(p, bg=FUNDO)
    rodape.pack(side="bottom", fill="x", padx=28, pady=(0, 20))
    entrada = campo(rodape)
    entrada.pack(side="left", fill="x", expand=True, ipady=8, padx=(0, 10))
    caixa = tk.Text(p, font=("Segoe UI", 11), fg=TEXTO, bg=PAINEL, relief="flat", wrap="word",
                    state="disabled", padx=16, pady=12, spacing3=8, height=8, highlightthickness=0)
    caixa.pack(fill="both", expand=True, padx=28, pady=(0, 12))
    caixa.tag_config("vega", foreground=CIANO)
    caixa.tag_config("voce", foreground=TEXTO, justify="right")
    caixa.tag_config("aviso", foreground=OURO)

    estado = {"modo": "iniciando", "fase": 0.0, "ate": 0.0}

    def escrever(texto, estilo):
        caixa.config(state="normal")
        caixa.insert("end", texto + "\n", estilo)
        caixa.see("end")
        caixa.config(state="disabled")

    def limpar():
        caixa.config(state="normal")
        caixa.delete("1.0", "end")
        caixa.config(state="disabled")

    def enviar(_=None):
        texto = entrada.get().strip().lower()
        entrada.delete(0, "end")
        if not texto:
            return
        mostrar("Você: " + texto)

        def tarefa():
            comtypes.CoInitialize()
            try:
                if not executar(texto):
                    mostrar(None)
            except OSError:
                falar("Não consegui abrir isso.")

        threading.Thread(target=tarefa, daemon=True).start()

    entrada.bind("<Return>", enviar)
    Botao(rodape, "Limpar", limpar, largura=90).pack(side="right")
    ir("Conversa")
    barra_escura(janela)

    def animar():
        orbe.delete("all")
        cx, cy = (orbe.winfo_width() or 400) / 2, 95
        falando = time.time() < estado["ate"]
        texto = None
        if ditado["ativo"]:
            cor, forca, texto = OURO, 7, "Ditando: fale e eu escrevo"
        elif falando:
            cor, forca, texto = OURO, 15, "Respondendo"
        elif estado["modo"] == "ouvindo":
            cor, forca, texto = CIANO, 7, "Ouvindo você"
        else:
            cor, forca = APAGADO, 2
        estado["fase"] += 0.28 if falando else 0.12
        for i in range(4, 0, -1):
            raio = 34 + i * 17 + forca * math.sin(estado["fase"] - i * 0.8)
            orbe.create_oval(cx - raio, cy - raio, cx + raio, cy + raio,
                             fill=misturar(cor, FUNDO, 0.45 + i * 0.11), outline="")
        miolo = 34 + forca * 0.4 * math.sin(estado["fase"])
        orbe.create_oval(cx - miolo, cy - miolo, cx + miolo, cy + miolo, fill=cor, outline="")
        if texto and estado["modo"] != "erro":
            status.config(text=texto, fg=cor)
        aviso_ditado.config(text="● Ditado ligado" if ditado["ativo"] else "")
        janela.after(50, animar)

    def atualizar():
        prefixo = f"{NOME}: "
        while not mensagens.empty():
            texto = mensagens.get()
            if texto is None:
                janela.destroy()
                return
            if texto == "Ouvindo...":
                estado["modo"] = "ouvindo"
            elif texto.startswith(prefixo):
                estado["ate"] = time.time() + 2.5
                escrever(texto[len(prefixo):], "vega")
            elif texto.startswith("Você: "):
                escrever(texto[6:], "voce")
            else:
                if texto.startswith("Erro"):
                    estado["modo"] = "erro"
                    status.config(text="Algo deu errado", fg=OURO)
                escrever(texto, "aviso")
        janela.after(100, atualizar)

    escrever(f'Diga "{NOME}" e o que você precisa.', "aviso")
    threading.Thread(target=aquecer_cache, daemon=True).start()
    threading.Thread(target=assistente, daemon=True).start()
    atualizar()
    animar()
    janela.mainloop()

if __name__ == "__main__":
    carregar_dados()
    abrir_janela()
