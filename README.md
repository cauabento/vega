# Vega

Assistente de voz em português para Windows. Você diz **"Vega"** e o que precisa, e ele abre sites e programas, toca músicas, pesquisa, faz contas, cria timers, controla o volume e muito mais.

<img width="1600" height="900" alt="vega" src="https://github.com/user-attachments/assets/6a50a4f6-2a6b-403d-a40c-006e12c31f1e" />

**Baixar o programa pronto:** [Vega.exe (última versão)](https://github.com/cauabento/vega/releases/latest/download/Vega.exe)

> **Aviso de segurança:** o Windows (SmartScreen) ou o antivírus pode alertar ao abrir o `Vega.exe`. Isso é um falso positivo comum em programas feitos em Python e empacotados com PyInstaller, ainda mais quando o arquivo não tem assinatura digital. O código-fonte é aberto e está todo neste repositório. Se preferir não confiar no executável, você pode [rodar pelo código](#como-rodar-pelo-código) ou [gerar o `.exe` você mesmo](#gerar-o-executável).
>
> Se o SmartScreen aparecer, clique em **Mais informações** e depois em **Executar assim mesmo**.

## O que ele faz

| Categoria | Exemplos de comandos |
|---|---|
| Abrir e fechar | "Vega, abrir o YouTube", "Vega, fechar a calculadora", "Vega, fechar tudo" |
| Internet | "Vega, pesquisar receita de bolo", "Vega, tocar Legião Urbana", "Vega, previsão do tempo em Recife" |
| Som e música | "Vega, aumentar o volume", "Vega, pausar", "Vega, próxima música" |
| Ajudante | "Vega, que horas são", "Vega, quanto é 25 vezes 4", "Vega, anotar comprar pão", "Vega, me avise em 5 minutos" |
| Computador | "Vega, tirar print", "Vega, bloquear o computador", "Vega, desligar o computador" (sempre pede confirmação) |

Ele também abre qualquer programa instalado no Menu Iniciar do Windows.

## Como rodar pelo código

Requisitos: Windows 10 ou 11, microfone e internet. Recomendado **Python 3.12** (o `pyaudio` ainda não tem versão pronta para as mais novas).

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

## Gerar o executável

```
pip install pyinstaller
pyinstaller --onefile --noconsole --name Vega --collect-all speech_recognition --collect-all edge_tts --hidden-import pyttsx3.drivers --hidden-import pyttsx3.drivers.sapi5 --collect-submodules comtypes main.py
```

O arquivo fica em `dist/Vega.exe`.

## Tecnologias

- **Python 3.12**
- **Tkinter**: interface com animação das barras de áudio e conversa
- **SpeechRecognition**: reconhecimento da voz em português
- **edge-tts** e **pyttsx3**: voz do assistente, com a voz do Windows como reserva
- **ctypes**: integração direta com o Windows (teclas de mídia, janelas, atalhos)
- **PyInstaller**: empacotamento em `.exe`

## Como funciona

- Uma *thread* separada escuta o microfone sem travar a janela e conversa com a interface por uma fila de mensagens.
- O comando só é executado quando a frase contém o nome do assistente. O nome aceita variações que o reconhecimento costuma escrever.
- A resposta falada é dividida em frases: enquanto uma toca, a próxima já é gerada. Frases já faladas ficam em cache para saírem na hora.
- Ações perigosas, como desligar ou reiniciar, exigem confirmação e podem ser canceladas.

## Privacidade e limitações

- O áudio da sua voz é enviado ao serviço de reconhecimento do Google, e o texto das respostas é enviado ao serviço de voz da Microsoft. Por isso é preciso estar online.
- O reconhecimento usa a chave gratuita da biblioteca, indicada para testes e uso pessoal.
- Funciona apenas no Windows.
- As anotações ficam salvas só no seu computador, na pasta do usuário.

## Roadmap

- [ ] Versão Pro com mais recursos (em desenvolvimento)
- [ ] Reconhecimento de voz que funcione sem internet
- [ ] Comandos personalizados criados pelo usuário

## Autor

Feito por **[Cauã Bento]** ([@cauabento](https://github.com/cauabento)).

## Licença

Distribuído sob a licença MIT. Veja o arquivo [LICENSE](LICENSE) para mais detalhes.
