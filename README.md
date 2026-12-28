DESKDECK - TUTORIAL DE INSTALACAO (PC + APP ANDROID)

Este guia explica como instalar as bibliotecas Python no PC,
executar o agente local (deskdeck_agent.py) e conectar o app
Android DeskDeck.


----------------------------------------------------------------
1. REQUISITOS
----------------------------------------------------------------
No PC (Windows 10/11):
- Python 3.10 ou superior (marque "Add Python to PATH" na instalacao)
- Placa NVIDIA com drivers instalados (para leitura de GPU via nvidia-smi)
- Opcional: MSI Afterburner + RivaTuner Statistics Server (RTSS)
  para exibicao de FPS em jogos

No Android:
- Android Studio (para compilar/instalar o app no celular)
- Cabo USB (com Depuracao USB ativada) ou mesma rede Wi-Fi do PC


----------------------------------------------------------------
2. INSTALAR AS BIBLIOTECAS PYTHON
----------------------------------------------------------------
Abra o PowerShell ou Prompt de Comando (CMD) e execute:

  python -m pip install --upgrade pip
  pip install psutil websockets pyautogui pycaw comtypes screen-brightness-control obsws-python

O que cada biblioteca faz:
- psutil                    : CPU, RAM, disco, rede e processos
- websockets                : comunicacao em tempo real com o app
- pyautogui                 : atalhos de teclado (fallback)
- pycaw + comtypes          : mixer de audio, mudo do mic e volume por app
- screen-brightness-control : controle de brilho da tela (opcional)
- obsws-python              : comandos e status do OBS Studio via WebSocket

Dica: se preferir nao controlar o brilho, pode omitir
"screen-brightness-control".


----------------------------------------------------------------
3. EXECUTAR O AGENTE NO PC
----------------------------------------------------------------
No terminal, entre na pasta do projeto e inicie o agente:

  cd E:\Deskdeck
  python deskdeck_agent.py

Saida esperada:
  DeskDeck Agent rodando em ws://0.0.0.0:8787/ws

Configuracao opcional (no topo do arquivo deskdeck_agent.py):
- PORT  = 8787  (porta do WebSocket; deve ser a mesma no app)
- TOKEN = ""    (senha opcional; se definir aqui, informe igual no app)

Se o celular conectar por Wi-Fi e nao encontrar o PC, libere a
porta 8787 TCP no Firewall do Windows:
  1. Pesquise "Windows Defender Firewall com Seguranca Avancada"
  2. Regras de Entrada -> Nova Regra -> Porta -> TCP -> 8787
  3. Permitir a conexao -> Concluir


----------------------------------------------------------------
4. INSTALAR O APP ANDROID
----------------------------------------------------------------
1. Abra a pasta E:\Deskdeck no Android Studio.
2. Aguarde a sincronizacao do Gradle terminar.
3. No celular Android, ative "Opcoes do desenvolvedor" e
   "Depuracao USB" (caso instale via cabo).
4. Conecte o celular e clique em Run (play verde) no Android Studio.

Observacao: se voce ja tinha uma versao anterior do app instalada,
basta reinstalar por cima — o banco local atualiza o botao
"Print Tela" automaticamente para captura direta (Win+PrintScreen).


----------------------------------------------------------------
5. CONECTAR O APP AO PC
----------------------------------------------------------------
Opcao A - Cabo USB (menor latencia):
  Com o celular conectado, execute no terminal do PC:
    adb reverse tcp:8787 tcp:8787
  No app -> aba Conectar -> selecione "PC via Cabo USB" (127.0.0.1:8787).

Opcao B - Wi-Fi (sem cabo):
  1. Descubra o IP do PC no terminal com:
       ipconfig
     (procure por "Endereco IPv4", ex.: 192.168.0.74)
  2. No app -> aba Conectar -> informe esse IP e porta 8787.
  3. Certifique-se de que PC e celular estao na mesma rede Wi-Fi.


----------------------------------------------------------------
6. ATIVAR CONTROLES DO OBS (OPCIONAL)
----------------------------------------------------------------
1. No OBS, abra Ferramentas -> Configuracoes do servidor WebSocket,
   habilite o servidor e mantenha a porta 4455 (ou configure outra).
   Defina uma senha no OBS.
2. No mesmo PowerShell em que vai iniciar o agente, configure:

  $env:OBS_HOST = "127.0.0.1"
  $env:OBS_PORT = "4455"
  $env:OBS_PASSWORD = "a-mesma-senha-configurada-no-OBS"
  $env:OBS_MIC_INPUT = "Mic/Aux"
  python deskdeck_agent.py

OBS_HOST pode apontar para outra maquina se o OBS estiver remoto.
OBS_MIC_INPUT deve ser o nome exato do input de audio no OBS.
Os botoes de cena e fonte tambem usam nomes exatos (os exemplos
iniciais sao Main, Camera, Screen, BRB e Webcam); edite-os no Deck
se os nomes no seu OBS forem diferentes.

O status do OBS aparece no Painel quando o agente consegue conectar.
Se nao conectar, confira a senha, host e porta no terminal do agente.


----------------------------------------------------------------
7. ATIVAR FPS EM JOGOS (OPCIONAL)
----------------------------------------------------------------
1. Instale o MSI Afterburner marcando a opcao
   "RivaTuner Statistics Server (RTSS)" no instalador.
2. Abra o MSI Afterburner e o RTSS antes de abrir o jogo.
   (Voce pode deixar o "On-Screen Display" desligado no RTSS se
   nao quiser numeros aparecendo na tela do jogo.)
3. Com o jogo aberto e o deskdeck_agent.py rodando, o card de
   FPS no Painel passa a mostrar o FPS real e o nome do jogo.


----------------------------------------------------------------
8. SOLUCAO DE PROBLEMAS RAPIDOS
----------------------------------------------------------------
- "python" nao reconhecido:
  Reinstale o Python marcando "Add Python to PATH" ou use "py".

- Erro ao conectar no Wi-Fi:
  Confira se o IP esta correto (ipconfig), se o deskdeck_agent.py
  esta aberto e se a porta 8787 TCP esta liberada no Firewall.

- Mute de microfone ou slider de volume nao funcionam:
  Confirme que instalou: pip install pycaw comtypes
  e reinicie o python deskdeck_agent.py.

- Brilho nao altera no monitor externo:
  O monitor precisa suportar DDC/CI (alguns modelos ignoram o comando).

- FPS mostra "Sem RTSS" ou "--":
  Normal na area de trabalho ou sem o RTSS aberto. Abra o RTSS e um jogo.

- OBS aparece desconectado ou os botoes nao funcionam:
  Atualize o agente (copie a versao nova pelo app ou use este arquivo),
  instale obsws-python, habilite o servidor WebSocket do OBS e confira
  OBS_HOST, OBS_PORT e OBS_PASSWORD no mesmo terminal do agente.

- Uso da GPU em 0%:
  O agente usa o comando "nvidia-smi" (placas NVIDIA). Teste no terminal:
    nvidia-smi

================================================================
