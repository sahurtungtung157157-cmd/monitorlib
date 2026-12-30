# MonitorLib

**Identificação, consulta e monitoramento de monitores no Windows usando apenas a biblioteca padrão do Python.**

O MonitorLib descobre quais monitores estão conectados, informa resolução, posição, geometria, taxa de atualização e qual é o monitor primário, e acompanha em tempo real conexões, desconexões e mudanças de configuração. Tudo por meio de chamadas `ctypes` às APIs nativas do Windows — sem `pywin32`, sem WMI, sem Tkinter/PySide6 e sem qualquer dependência de terceiros em tempo de execução.

## Sumário

- [Visão geral](#visão-geral)
- [Instalação](#instalação)
- [Requisitos](#requisitos)
- [Início rápido](#início-rápido)
- [Referência da API](#referência-da-api)
- [Tratamento de erros](#tratamento-de-erros)
- [Múltiplos monitores](#múltiplos-monitores)
- [Monitoramento em tempo real](#monitoramento-em-tempo-real)
- [Limitações](#limitações)
- [Arquitetura interna](#arquitetura-interna)
- [Testes](#testes)
- [Exemplos](#exemplos)
- [Licença](#licença)
- [Contribuindo](#contribuindo)

## Visão geral

**Recursos principais**

- Lista todos os monitores ativos com ID, nome, resolução, posição, geometria, taxa de atualização e indicação de primário.
- Calcula a tela virtual (caixa delimitadora de todos os monitores), inclusive quando há coordenadas negativas.
- Monitora mudanças em tempo real com `watch()`: conexão, desconexão, mudança de resolução e mudança de configuração, com callbacks específicos por tipo de evento.
- Modelo de dados imutável (`Monitor`, `MonitorEvent`) e exceções claras (`MonitorLibError`, `MonitorDetectionError`, `MonitorNotFoundError`).
- Sem dependências de runtime, sem interface gráfica e sem necessidade de privilégios de administrador para consultas normais.
- Arquitetura isolada por backend, preparada para Linux e macOS no futuro.

**Status e compatibilidade**

| Item | Situação |
| --- | --- |
| Versão | `1.0.0` (`monitorlib.__version__`) |
| Plataforma | Windows 10 e Windows 11 (backend Windows implementado) |
| Outras plataformas | Linux e macOS ainda não implementados: as consultas levantam `MonitorDetectionError` |
| Python | 3.11 ou superior |
| Dependências de runtime | Nenhuma (somente biblioteca padrão) |
| Interface gráfica | Nenhuma (não usa Tkinter, PySide6, PyQt nem event loop de GUI) |
| Licença | MIT |

## Instalação

### Instalação direta do GitHub

Para instalar a versão atual deste repositório, sem precisar clonar o projeto:

```powershell
python -m pip install git+https://github.com/sahurtungtung157157-cmd/monitorlib.git
```

### Instalação a partir de um checkout

Se você já clonou ou baixou o projeto, execute na raiz (onde está o `pyproject.toml`):

```powershell
python -m pip install .
```

Para desenvolver e executar os testes, instale o checkout em modo editável com as ferramentas do extra `dev`:

```powershell
python -m pip install -e ".[dev]"
```

Confirme a instalação importando o pacote:

```python
import monitorlib

print(monitorlib.__version__)  # 1.0.0
```

Observações:

- O nome importável é `monitorlib`. O código do pacote fica no diretório aninhado `monitorlib/monitorlib/` dentro da raiz do projeto.
- Não é necessário executar como administrador para consultas normais de configuração de exibição. Se o sistema operacional ou a sessão negar acesso, uma `MonitorDetectionError` é levantada (veja [Tratamento de erros](#tratamento-de-erros)).
- Não há dependências de runtime para instalar.

## Requisitos

- **Python 3.11 ou superior.**
- **Windows 10 ou Windows 11.**
- **Somente biblioteca padrão do Python** (`ctypes`, `threading`, `logging`, `dataclasses`, `enum`, `time` etc.). Nenhuma dependência de runtime de terceiros.
- **Nenhuma biblioteca de GUI** (sem Tkinter, PySide6, PyQt etc.), sem `pywin32` e sem WMI.
- Privilégios de administrador não são esperados para consultas normais de exibição.

## Início rápido

```python
import monitorlib

print("Versão:", monitorlib.__version__)

monitores = monitorlib.get_monitors()
print(monitorlib.count(), "monitor(es) detectado(s)")

primario = monitorlib.primary()
print("Primário:", primario)
print("Nomes:", monitorlib.names())

print("Resolução do monitor 1:", monitorlib.resolution(1))
print("Posição do monitor 1:", monitorlib.position(1))
print("Geometria do monitor 1:", monitorlib.geometry(1))

for monitor in monitorlib.get_monitors():
    print(
        f"#{monitor.id} {monitor.name}: {monitor.width}x{monitor.height} "
        f"em ({monitor.x}, {monitor.y}) - primário={monitor.primary}"
    )
```

Exemplo de saída (ilustrativo — os valores abaixo são apenas uma demonstração; os dados reais dependem dos monitores do seu computador):

```text
Versão: 1.0.0
2 monitor(es) detectado(s)
Primário: #1 Dell U2415 - 1920x1080 @ 60 Hz at (0, 0) [primary]
Nomes: ['Dell U2415', 'Dell P2419H']
Resolução do monitor 1: (1920, 1080)
Posição do monitor 1: (0, 0)
Geometria do monitor 1: (0, 0, 1920, 1080)
#1 Dell U2415: 1920x1080 em (0, 0) - primário=True
#2 Dell P2419H: 1920x1080 em (1920, 0) - primário=False
```

Os scripts prontos em `examples/` cobrem esses mesmos casos e mais alguns (veja [Exemplos](#exemplos)). Para acompanhar mudanças em tempo real, veja [Monitoramento em tempo real](#monitoramento-em-tempo-real).

## Referência da API

Todos os nomes públicos são exportados diretamente no pacote de nível superior:

```python
import monitorlib
```

| Grupo | Itens |
| --- | --- |
| Versão | `__version__` |
| Modelo de dados | `Monitor` |
| Identificação | `get_monitors()`, `count()`, `primary()`, `names()`, `get_monitor(monitor_id)` |
| Resolução e dimensões | `resolution(monitor_id)`, `width(monitor_id)`, `height(monitor_id)`, `refresh_rate(monitor_id)`, `is_primary(monitor_id)` |
| Posicionamento | `position(monitor_id)`, `geometry(monitor_id)`, `virtual_screen()` |
| Monitoramento | `watch(...)`, `MonitorWatcher`, `MonitorEventType`, `MonitorEvent` |
| Exceções | `MonitorLibError`, `MonitorDetectionError`, `MonitorNotFoundError` |

Convenções usadas nesta referência:

- `monitor_id` é um `int` entre `1` e a quantidade de monitores do snapshot atual. Valores `bool` (`True`/`False`) e qualquer outro tipo não inteiro são rejeitados com `TypeError`.
- As funções que recebem `monitor_id` levantam `MonitorNotFoundError` quando o ID não existe no snapshot atual e `MonitorDetectionError` quando a enumeração do Windows falha. Essas exceções estão detalhadas em [Tratamento de erros](#tratamento-de-erros).
- Cada consulta faz uma nova enumeração dos monitores (não há cache entre chamadas). Por isso, os IDs valem para o snapshot atual e podem mudar quando a configuração de monitores muda; veja [Limitações](#limitações).

### Modelo `Monitor`

`Monitor` é um dataclass congelado (imutável) que representa um monitor no snapshot atual.

| Atributo | Tipo | Descrição |
| --- | --- | --- |
| `id` | `int` | Identificador de 1 a N atribuído à posição do monitor no snapshot ordenado atual. Não é um identificador permanente de hardware. |
| `name` | `str` | Nome do monitor conforme informado pelo Windows (`EnumDisplayDevices`). Pode ser genérico (por exemplo, `"Generic PnP Monitor"`) ou um caminho de dispositivo. |
| `width` | `int` | Largura em pixels. |
| `height` | `int` | Altura em pixels. |
| `x` | `int` | Coordenada X do canto superior esquerdo no espaço virtual de exibição (pode ser negativa). |
| `y` | `int` | Coordenada Y do canto superior esquerdo no espaço virtual de exibição (pode ser negativa). |
| `primary` | `bool` | `True` se o monitor é o primário. |
| `refresh_rate` | `int \| None` | Taxa de atualização em Hz informada pelo Windows para o modo de exibição atual, ou `None` quando não há um valor válido. |
| `device_name` | `str` | Identidade do dispositivo no Windows, por exemplo `\\.\DISPLAY1`. Fica oculto em `repr()` e `str()`. |

Propriedades:

| Propriedade | Retorno | Equivalente a |
| --- | --- | --- |
| `resolution` | `tuple[int, int]` | `(width, height)` |
| `position` | `tuple[int, int]` | `(x, y)` |
| `bounds` | `tuple[int, int, int, int]` | `(x, y, width, height)` |

```python
import monitorlib

monitor = monitorlib.primary()

print(monitor.id)           # 1
print(monitor.name)         # Dell U2415
print(monitor.resolution)   # (1920, 1080)
print(monitor.position)     # (0, 0)
print(monitor.bounds)       # (0, 0, 1920, 1080)
print(monitor.device_name)  # \\.\DISPLAY1

print(repr(monitor))
# Exemplo ilustrativo:
# Monitor(id=1, name='Dell U2415', width=1920, height=1080, x=0, y=0, primary=True, refresh_rate=60)

print(str(monitor))
# Exemplo ilustrativo:
# #1 Dell U2415 - 1920x1080 @ 60 Hz at (0, 0) [primary]
```

Regras de formatação (os valores abaixo são exemplos ilustrativos):

- `repr(monitor)` tem o formato `Monitor(id=1, name='Dell U2415', width=1920, height=1080, x=0, y=0, primary=True, refresh_rate=60)`. O campo `device_name` não aparece. Quando `refresh_rate` é `None`, o campo aparece como `refresh_rate=None`.
- `str(monitor)` tem o formato `#1 Dell U2415 - 1920x1080 @ 60 Hz at (0, 0) [primary]`.
  - O trecho ` @ 60 Hz` é omitido quando `refresh_rate` é `None`: `#1 Dell U2415 - 1920x1080 at (0, 0) [primary]`.
  - O trecho ` [primary]` aparece somente no monitor primário: `#2 Dell P2419H - 1920x1080 @ 60 Hz at (1920, 0)`.
- `device_name` fica fora de `repr()` e `str()`; use-o diretamente quando precisar identificar o dispositivo (por exemplo, para reconhecer o mesmo monitor entre snapshots e eventos).

### Identificação

#### `get_monitors()`

```text
get_monitors() -> list[Monitor]
```

Retorna um snapshot novo dos monitores conectados, obtido dos dados reais do Windows a cada chamada (não há cache). A lista é ordenada com o monitor primário primeiro e, em seguida, por `x`, `y`, `name` e `device_name`. Os IDs (`1..N`) são atribuídos às posições nessa ordem ordenada.

- **Parâmetros:** nenhum.
- **Retorno:** `list[Monitor]` — lista ordenada; nunca vazia em caso de sucesso.
- **Exceções:** `MonitorDetectionError` se a enumeração do Windows falhar ou se nenhum monitor for encontrado.

```python
import monitorlib

monitores = monitorlib.get_monitors()
for monitor in monitores:
    print(monitor.id, monitor.name, monitor.resolution)
```

#### `count()`

```text
count() -> int
```

Retorna a quantidade de monitores detectados no momento da chamada.

- **Parâmetros:** nenhum.
- **Retorno:** `int` — número de monitores.
- **Exceções:** `MonitorDetectionError` nas mesmas condições de `get_monitors()`.

```python
import monitorlib

print(monitorlib.count())  # exemplo: 2
```

#### `primary()`

```text
primary() -> Monitor
```

Retorna o monitor primário do snapshot atual.

- **Parâmetros:** nenhum.
- **Retorno:** `Monitor` com `primary=True`.
- **Exceções:** `MonitorDetectionError` se o Windows não informar um monitor primário ou se a enumeração falhar.

```python
import monitorlib

primario = monitorlib.primary()
print(primario.name, primario.resolution, primario.position)
```

#### `names()`

```text
names() -> list[str]
```

Retorna os nomes de todos os monitores detectados, na ordem do snapshot atual.

- **Parâmetros:** nenhum.
- **Retorno:** `list[str]`.
- **Exceções:** `MonitorDetectionError`.

```python
import monitorlib

print(monitorlib.names())  # exemplo: ['Dell U2415', 'Dell P2419H']
```

#### `get_monitor(monitor_id)`

```text
get_monitor(monitor_id: int) -> Monitor
```

Retorna o monitor cujo `id` é `monitor_id` no snapshot atual.

- **Parâmetros:** `monitor_id` (`int`) — ID de `1` até `count()`. Valores `bool` não são aceitos.
- **Retorno:** `Monitor`.
- **Exceções:** `TypeError` se `monitor_id` não for `int` (incluindo `bool`, `float`, `str` etc.); `MonitorNotFoundError` se o ID não existir (o atributo `.monitor_id` da exceção contém o ID solicitado); `MonitorDetectionError` se a enumeração falhar.

```python
import monitorlib

monitor = monitorlib.get_monitor(1)
print(monitor.name, monitor.bounds)

try:
    monitorlib.get_monitor(99)
except monitorlib.MonitorNotFoundError as exc:
    print("ID inexistente:", exc.monitor_id)
```

### Resolução e dimensões

As funções desta seção aceitam `monitor_id: int` e levantam `TypeError` para tipos inválidos, `MonitorNotFoundError` para um ID inexistente e `MonitorDetectionError` se a enumeração do Windows falhar.

#### `resolution(monitor_id)`

```text
resolution(monitor_id: int) -> tuple[int, int]
```

Retorna a resolução do monitor em pixels.

- **Parâmetros:** `monitor_id` (`int`).
- **Retorno:** `tuple[int, int]` — `(width, height)`.
- **Exceções:** `TypeError`, `MonitorNotFoundError`, `MonitorDetectionError`.

```python
import monitorlib

largura, altura = monitorlib.resolution(1)
print(f"{largura}x{altura}")  # exemplo: 1920x1080
```

#### `width(monitor_id)`

```text
width(monitor_id: int) -> int
```

Retorna apenas a largura do monitor em pixels.

- **Parâmetros:** `monitor_id` (`int`).
- **Retorno:** `int` — largura.
- **Exceções:** `TypeError`, `MonitorNotFoundError`, `MonitorDetectionError`.

```python
import monitorlib

print(monitorlib.width(1))  # exemplo: 1920
```

#### `height(monitor_id)`

```text
height(monitor_id: int) -> int
```

Retorna apenas a altura do monitor em pixels.

- **Parâmetros:** `monitor_id` (`int`).
- **Retorno:** `int` — altura.
- **Exceções:** `TypeError`, `MonitorNotFoundError`, `MonitorDetectionError`.

```python
import monitorlib

print(monitorlib.height(1))  # exemplo: 1080
```

#### `refresh_rate(monitor_id)`

```text
refresh_rate(monitor_id: int) -> int | None
```

Retorna a taxa de atualização do monitor, em Hz, conforme informada pelo Windows para o modo de exibição atual. Quando o Windows não consegue informar uma taxa válida, retorna `None` — a biblioteca não inventa números.

- **Parâmetros:** `monitor_id` (`int`).
- **Retorno:** `int | None` — taxa em Hz ou `None`.
- **Exceções:** `TypeError`, `MonitorNotFoundError`, `MonitorDetectionError`.

```python
import monitorlib

taxa = monitorlib.refresh_rate(1)
if taxa is None:
    print("Taxa de atualização indisponível")
else:
    print(f"{taxa} Hz")
```

#### `is_primary(monitor_id)`

```text
is_primary(monitor_id: int) -> bool
```

Informa se o monitor é o primário.

- **Parâmetros:** `monitor_id` (`int`).
- **Retorno:** `bool` — `True` se for o monitor primário; `False` caso contrário.
- **Exceções:** `TypeError`, `MonitorNotFoundError`, `MonitorDetectionError`.

```python
import monitorlib

print(monitorlib.is_primary(1))  # exemplo: True
```

### Posicionamento

As funções `position` e `geometry` aceitam `monitor_id: int` e levantam `TypeError` para tipos inválidos, `MonitorNotFoundError` para um ID inexistente e `MonitorDetectionError` se a enumeração do Windows falhar.

#### `position(monitor_id)`

```text
position(monitor_id: int) -> tuple[int, int]
```

Retorna a posição do canto superior esquerdo do monitor, em pixels, no espaço virtual de exibição. As coordenadas podem ser negativas (monitores à esquerda ou acima do primário).

- **Parâmetros:** `monitor_id` (`int`).
- **Retorno:** `tuple[int, int]` — `(x, y)`.
- **Exceções:** `TypeError`, `MonitorNotFoundError`, `MonitorDetectionError`.

```python
import monitorlib

x, y = monitorlib.position(1)
print(f"canto superior esquerdo em ({x}, {y})")  # exemplo: (0, 0)
```

#### `geometry(monitor_id)`

```text
geometry(monitor_id: int) -> tuple[int, int, int, int]
```

Retorna a geometria completa do monitor: posição e dimensões.

- **Parâmetros:** `monitor_id` (`int`).
- **Retorno:** `tuple[int, int, int, int]` — `(x, y, width, height)`.
- **Exceções:** `TypeError`, `MonitorNotFoundError`, `MonitorDetectionError`.

```python
import monitorlib

x, y, largura, altura = monitorlib.geometry(1)
print(x, y, largura, altura)  # exemplo: 0 0 1920 1080
```

#### `virtual_screen()`

```text
virtual_screen() -> tuple[int, int]
```

Retorna as dimensões totais, em pixels, da caixa delimitadora de todos os retângulos de monitor atuais. A origem (que pode ser negativa) não é retornada; apenas largura e altura totais.

Por exemplo, com um monitor de 1920 pixels de largura em `x = -1920` e outro de 1920 pixels de largura em `x = 0`, a largura total é `3840`.

- **Parâmetros:** nenhum.
- **Retorno:** `tuple[int, int]` — `(total_width, total_height)`.
- **Exceções:** `MonitorDetectionError` se a enumeração do Windows falhar ou se nenhum monitor for encontrado.

```python
import monitorlib

largura_total, altura_total = monitorlib.virtual_screen()
print(f"Tela virtual: {largura_total}x{altura_total}")  # exemplo: 3840x1080
```

### Monitoramento

#### `watch()`

```text
watch(
    callback=None,
    *,
    on_connect=None,
    on_disconnect=None,
    on_resolution_change=None,
    on_configuration_change=None,
    interval: float = 0.5,
) -> MonitorWatcher
```

Cria **e já inicia** um `MonitorWatcher`: uma thread daemon em segundo plano reenumera a configuração real de monitores a cada `interval` segundos e compara os snapshots para gerar eventos (`MonitorEvent`). Não é necessário chamar `start()` no valor retornado.

| Parâmetro | Tipo | Padrão | Descrição |
| --- | --- | --- | --- |
| `callback` | `Callable[[MonitorEvent], None] \| None` | `None` | Chamado para **todos** os eventos, de qualquer tipo. |
| `on_connect` | `Callable[[MonitorEvent], None] \| None` | `None` | Chamado adicionalmente nos eventos `CONNECTED`. Somente por palavra-chave. |
| `on_disconnect` | `Callable[[MonitorEvent], None] \| None` | `None` | Chamado adicionalmente nos eventos `DISCONNECTED`. Somente por palavra-chave. |
| `on_resolution_change` | `Callable[[MonitorEvent], None] \| None` | `None` | Chamado adicionalmente nos eventos `RESOLUTION_CHANGED`. Somente por palavra-chave. |
| `on_configuration_change` | `Callable[[MonitorEvent], None] \| None` | `None` | Chamado adicionalmente nos eventos `CONFIGURATION_CHANGED`. Somente por palavra-chave. |
| `interval` | `float` | `0.5` | Intervalo, em segundos, entre as reenumerações. Deve ser um número finito maior que zero. Somente por palavra-chave. |

- **Parâmetros:** veja a tabela acima. Todos os callbacks são opcionais e recebem exatamente um argumento: um `MonitorEvent`.
- **Retorno:** `MonitorWatcher` já em execução. Não existe parâmetro `autostart` — `watch()` sempre retorna o watcher iniciado.
- **Exceções:** `TypeError` se um callback não for chamável (ou `None`) ou se `interval` não for `int`/`float`; `ValueError` se `interval` não for um número finito maior que zero; `MonitorDetectionError` se o snapshot inicial (linha de base) não puder ser obtido. Depois de iniciado, erros durante a leitura periódica e exceções lançadas por callbacks são capturados, registrados via `logging` no logger `monitorlib.core` e não interrompem o watcher; veja [Tratamento de erros](#tratamento-de-erros).

```python
import monitorlib

def ao_conectar(event):
    print(f"Conectado: {event.monitor}")

def ao_mudar_resolucao(event):
    antigo, novo = event.previous, event.monitor
    print(f"{novo.name}: {antigo.width}x{antigo.height} -> {novo.width}x{novo.height}")

watcher = monitorlib.watch(on_connect=ao_conectar, on_resolution_change=ao_mudar_resolucao)
try:
    ...
finally:
    watcher.stop()
```

Também é possível usar o watcher como gerenciador de contexto; ele é iniciado ao entrar no bloco `with` e parado ao sair:

```python
with monitorlib.watch(on_connect=ao_conectar) as watcher:
    ...
```

Um exemplo completo e executável está em [Monitoramento em tempo real](#monitoramento-em-tempo-real).

#### `MonitorEventType`

`MonitorEventType` é um `str, Enum` com os tipos de evento. `event.kind.value` devolve a string correspondente.

| Membro | Valor (`event.kind.value`) | Significado |
| --- | --- | --- |
| `CONNECTED` | `"connected"` | Um monitor passou a ser detectado. |
| `DISCONNECTED` | `"disconnected"` | Um monitor deixou de ser detectado. |
| `RESOLUTION_CHANGED` | `"resolution_changed"` | A largura ou a altura do monitor mudou. |
| `CONFIGURATION_CHANGED` | `"configuration_changed"` | Nome, posição, indicador de primário ou taxa de atualização mudou. |

```python
import monitorlib

print(monitorlib.MonitorEventType.CONNECTED.value)  # connected
```

#### `MonitorEvent`

`MonitorEvent` é um dataclass congelado (imutável) que descreve um evento emitido pelo watcher.

| Atributo | Tipo | Descrição |
| --- | --- | --- |
| `kind` | `MonitorEventType` | Tipo do evento. |
| `monitor` | `Monitor` | Monitor associado ao evento (veja a tabela de semântica abaixo). |
| `previous` | `Monitor \| None` | Estado anterior do monitor em eventos de mudança; `None` em `CONNECTED` e `DISCONNECTED`. |
| `timestamp` | `float` | Instante do evento como timestamp Unix (segundos desde 1º de janeiro de 1970). |

Semântica de cada tipo de evento:

| `kind` | Quando é emitido | `monitor` | `previous` |
| --- | --- | --- | --- |
| `CONNECTED` | Um novo monitor aparece. | O novo monitor. | `None` |
| `DISCONNECTED` | Um monitor deixa de ser detectado. | O último estado conhecido do monitor. | `None` |
| `RESOLUTION_CHANGED` | `width` ou `height` do monitor mudou. | O novo estado. | O estado anterior. |
| `CONFIGURATION_CHANGED` | `name`, posição (`x`/`y`), `primary` ou `refresh_rate` mudou. | O novo estado. | O estado anterior. |

- Os dois eventos de mudança (`RESOLUTION_CHANGED` e `CONFIGURATION_CHANGED`) podem ser emitidos para o mesmo monitor na mesma verificação.
- Um monitor que aparece ou desaparece é identificado pelo `device_name`.
- Em eventos de mudança, `previous` é sempre um `Monitor` (o estado anterior); em `CONNECTED` e `DISCONNECTED`, `previous` é `None`.

```python
import monitorlib

def registrar(event: monitorlib.MonitorEvent) -> None:
    print(f"[{event.kind.value}] {event.monitor} (timestamp={event.timestamp:.3f})")
    if event.previous is not None:
        print(f"    antes: {event.previous}")

with monitorlib.watch(callback=registrar):
    ...
```

#### `MonitorWatcher`

Classe que executa o monitoramento em uma thread daemon de segundo plano. Normalmente você não a instancia diretamente: use `watch()`, que cria e já inicia o watcher. Instanciar `MonitorWatcher` diretamente **não** inicia o monitoramento.

| Membro | Assinatura | Descrição |
| --- | --- | --- |
| `start()` | `start()` | Inicia a thread de monitoramento. Idempotente: chamar com o watcher já em execução não cria uma segunda thread. Retorna o próprio watcher (`self`). |
| `stop(timeout=5.0)` | `stop(timeout=5.0)` | Sinaliza para o watcher parar e aguarda a thread encerrar por até `timeout` segundos. Idempotente e seguro mesmo quando chamado de dentro de um callback. |
| `join(timeout=None)` | `join(timeout=None)` | Aguarda a thread de monitoramento terminar (por até `timeout` segundos; `None` espera até parar). Não solicita a parada: chame `stop()` antes se o watcher estiver em execução. |
| `is_running` | propriedade | `True` enquanto o watcher está em execução. |
| `with` | `with monitorlib.watch(...) as watcher:` | Gerenciador de contexto: inicia ao entrar e para ao sair. |

```python
import time

import monitorlib

watcher = monitorlib.watch(on_connect=lambda event: print("Conectado:", event.monitor))
try:
    print("Monitorando... Ctrl+C para sair.")
    while watcher.is_running:
        time.sleep(0.25)
except KeyboardInterrupt:
    pass
finally:
    watcher.stop()  # idempotente: pode ser chamado novamente sem problema
```

Com gerenciador de contexto, a parada é automática ao sair do bloco:

```python
import time

import monitorlib

with monitorlib.watch(on_connect=lambda event: print("Conectado:", event.monitor)) as watcher:
    try:
        while watcher.is_running:
            time.sleep(0.25)
    except KeyboardInterrupt:
        pass
# Ao sair do bloco `with`, o watcher já foi parado.
```

## Tratamento de erros

Hierarquia das exceções:

```text
Exception
└── MonitorLibError
    ├── MonitorDetectionError
    └── MonitorNotFoundError
```

Todas são importáveis diretamente de `monitorlib`:

| Exceção | Herda de | Quando ocorre |
| --- | --- | --- |
| `MonitorLibError` | `Exception` | Classe base de todas as exceções da biblioteca. Use-a para capturar qualquer erro esperado do MonitorLib. |
| `MonitorDetectionError` | `MonitorLibError` | Falha em chamada da API do Windows, falha de acesso/permissão ao consultar as exibições, nenhum monitor detectado, nenhum monitor primário informado pelo Windows ou plataforma não suportada (Linux/macOS). |
| `MonitorNotFoundError` | `MonitorLibError` | O ID de monitor solicitado não existe no snapshot atual. Expõe o atributo `monitor_id` com o ID solicitado. |

Exemplo de tratamento:

```python
import monitorlib

try:
    monitor = monitorlib.get_monitor(42)
except monitorlib.MonitorNotFoundError as exc:
    print(f"O monitor de ID {exc.monitor_id} não existe no snapshot atual.")
except monitorlib.MonitorDetectionError as exc:
    print(f"Falha ao consultar os monitores: {exc}")
except monitorlib.MonitorLibError as exc:
    print(f"Erro do MonitorLib: {exc}")
else:
    print("Monitor encontrado:", monitor)

# Tipo inválido para monitor_id: TypeError não é uma MonitorLibError.
try:
    monitorlib.get_monitor("1")  # também: get_monitor(True), get_monitor(1.0)
except TypeError as exc:
    print(f"Tipo inválido para monitor_id: {exc}")
```

Pontos importantes:

- **`TypeError` não é capturado por `except MonitorLibError`.** Ele indica um erro de tipo no argumento `monitor_id` (por exemplo, `"1"`, `1.0`, `True` ou `None`).
- **IDs válidos** são inteiros de `1` a `monitorlib.count()` no snapshot atual. Use `get_monitors()` para descobrir os IDs e os dados de cada monitor.
- **Erros de programação inesperados não são engolidos silenciosamente** pelas funções de consulta: apenas as exceções documentadas acima são levantadas para condições esperadas.

### Registro em log durante o monitoramento

O watcher é tolerante a falhas para continuar monitorando:

- Exceções lançadas por qualquer callback (`callback`, `on_connect`, `on_disconnect`, `on_resolution_change`, `on_configuration_change`) são capturadas, registradas via módulo `logging` no logger **`monitorlib.core`** e não interrompem o watcher nem impedem os demais callbacks de rodar.
- Falhas durante a leitura periódica dos monitores (o "polling") também são registradas no logger `monitorlib.core`, e o watcher continua em execução.
- A biblioteca registra as mensagens no logger `monitorlib.core`; para vê-las, configure o `logging` na sua aplicação. Por exemplo:

```python
import logging

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
```

Assim, um callback com defeito não derruba o monitoramento, mas o problema fica visível nos logs.

## Múltiplos monitores

O Windows organiza todos os monitores em um único espaço virtual de coordenadas, em pixels. O canto superior esquerdo do monitor primário é a origem `(0, 0)`; monitores à esquerda ou acima dele têm coordenadas negativas. Os monitores podem ter tamanhos e resoluções diferentes.

Exemplo de arranjo com três monitores (ilustrativo):

```text
+---------------------------+---------------------------+
|  #2 Dell P2419H           |  #1 Dell U2415 (primário) |
|  x = -1920, y = 0         |  x = 0, y = 0             |
|  1920 x 1080              |  1920 x 1080              |
+---------------------------+---------------------------+
                            |  #3 LG 27GL850            |
                            |  x = 0, y = -1440         |
                            |  2560 x 1440              |
                            +---------------------------+
```

- `#2` está à esquerda do primário: `dx = -1920`, `dy = 0`.
- `#3` está acima do primário: `dx = 0`, `dy = -1440`.
- `virtual_screen()` retorna `(4480, 2520)`: a caixa delimitadora vai de `x = -1920` a `x = 2560` e de `y = -1440` a `y = 1080`. A origem negativa não é retornada.

Exemplo completo (funciona também com um único monitor):

```python
import monitorlib

monitores = monitorlib.get_monitors()
primario = monitorlib.primary()

print(f"Monitores detectados: {len(monitores)}")
print(f"Primário: #{primario.id} {primario.name} em ({primario.x}, {primario.y})")

if len(monitores) == 1:
    print("Apenas um monitor conectado: não há posições relativas a calcular.")
else:
    for monitor in monitores:
        dx = monitor.x - primario.x
        dy = monitor.y - primario.y

        if monitor.primary:
            posicao = "é o monitor primário (referência)"
        else:
            lados = []
            if dx < 0:
                lados.append("à esquerda")
            elif dx > 0:
                lados.append("à direita")
            if dy < 0:
                lados.append("acima")
            elif dy > 0:
                lados.append("abaixo")
            if lados:
                posicao = " e ".join(lados) + " do primário"
            else:
                posicao = "mesma origem do primário"

        print(
            f"#{monitor.id} {monitor.name} | {monitor.width}x{monitor.height} "
            f"em ({monitor.x}, {monitor.y}) | dx={dx:+d}, dy={dy:+d} | {posicao}"
        )

largura_total, altura_total = monitorlib.virtual_screen()

# Caixa delimitadora total, calculada a partir dos retângulos reais.
min_x = min(m.x for m in monitores)
min_y = min(m.y for m in monitores)
max_x = max(m.x + m.width for m in monitores)
max_y = max(m.y + m.height for m in monitores)

print(f"Tela virtual: {largura_total}x{altura_total}")
print(f"Caixa delimitadora: x de {min_x} a {max_x}, y de {min_y} a {max_y}")
```

Exemplo de saída para o arranjo de três monitores mostrado acima (ilustrativo):

```text
Monitores detectados: 3
Primário: #1 Dell U2415 em (0, 0)
#1 Dell U2415 | 1920x1080 em (0, 0) | dx=+0, dy=+0 | é o monitor primário (referência)
#2 Dell P2419H | 1920x1080 em (-1920, 0) | dx=-1920, dy=+0 | à esquerda do primário
#3 LG 27GL850 | 2560x1440 em (0, -1440) | dx=+0, dy=-1440 | acima do primário
Tela virtual: 4480x2520
Caixa delimitadora: x de -1920 a 2560, y de -1440 a 1080
```

Observações:

- A classificação usa apenas as coordenadas reais: não é necessário que os monitores estejam encostados nem que tenham o mesmo tamanho. Um monitor na diagonal (por exemplo, `dx > 0` e `dy < 0`) é descrito como "à direita e acima do primário".
- **Com um único monitor**, o laço mostra apenas o primário, `virtual_screen()` retorna a resolução dele e não há posições relativas a calcular. O script `examples/multiple_monitors.py` trata esse caso com uma mensagem específica.
- A origem do monitor primário é, por definição do Windows, `(0, 0)`; ainda assim, o exemplo calcula `dx`/`dy` subtraindo as coordenadas do primário, o que funciona em qualquer arranjo.
- No script `examples/multiple_monitors.py`, além disso, há um resumo por lado (esquerda, direita, acima, abaixo) e a geometria completa da caixa delimitadora.

## Monitoramento em tempo real

`monitorlib.watch(...)` cria e já inicia um `MonitorWatcher`. Enquanto o watcher estiver ativo, uma thread daemon em segundo plano reenumera a configuração real de monitores a cada `interval` segundos, compara o snapshot novo com o anterior e emite eventos para o que mudou. Não é preciso event loop de GUI nem qualquer biblioteca gráfica.

### Exemplo completo

```python
import time

import monitorlib


def ao_conectar(event: monitorlib.MonitorEvent) -> None:
    print(f"[{event.kind.value}] Conectado: {event.monitor}")


def ao_desconectar(event: monitorlib.MonitorEvent) -> None:
    print(f"[{event.kind.value}] Desconectado: {event.monitor}")


def ao_mudar_resolucao(event: monitorlib.MonitorEvent) -> None:
    antigo, novo = event.previous, event.monitor
    print(
        f"[{event.kind.value}] {novo.name}: "
        f"{antigo.width}x{antigo.height} -> {novo.width}x{novo.height}"
    )


def ao_mudar_configuracao(event: monitorlib.MonitorEvent) -> None:
    antigo, novo = event.previous, event.monitor
    print(f"[{event.kind.value}] {novo.name} mudou de configuração")
    print(f"    antes: {antigo}")
    print(f"    agora: {novo}")


watcher = monitorlib.watch(
    on_connect=ao_conectar,
    on_disconnect=ao_desconectar,
    on_resolution_change=ao_mudar_resolucao,
    on_configuration_change=ao_mudar_configuracao,
    interval=0.5,
)

try:
    print("Monitorando... pressione Ctrl+C para sair.")
    while watcher.is_running:
        time.sleep(0.25)
except KeyboardInterrupt:
    print("Encerrando...")
finally:
    watcher.stop()  # sempre para o watcher, inclusive em caso de Ctrl+C
```

Exemplo de saída (ilustrativo — os eventos reais dependem do que acontecer no sistema):

```text
Monitorando... pressione Ctrl+C para sair.
[connected] Conectado: #2 Dell P2419H - 1920x1080 @ 60 Hz at (1920, 0)
[resolution_changed] Dell U2415: 1920x1080 -> 2560x1440
[configuration_changed] Dell U2415 mudou de configuração
    antes: #1 Dell U2415 - 2560x1440 @ 60 Hz at (0, 0) [primary]
    agora: #1 Dell U2415 - 2560x1440 @ 75 Hz at (0, 0) [primary]
[disconnected] Desconectado: #2 Dell P2419H - 1920x1080 @ 60 Hz at (1920, 0)
Encerrando...
```

### Callback genérico, callbacks específicos e gerenciador de contexto

- `callback` é chamado para **todos** os eventos, de qualquer tipo.
- `on_connect`, `on_disconnect`, `on_resolution_change` e `on_configuration_change` são chamados **adicionalmente** quando o evento é do tipo correspondente.
- Todo callback recebe **exatamente um argumento**: um `MonitorEvent`.
- Os callbacks são executados na thread de monitoramento do watcher. Evite trabalho longo ou bloqueante dentro deles; se precisar atualizar uma interface gráfica, delegue a atualização para a thread da sua aplicação.

```python
import time

import monitorlib


def registrar_evento(event: monitorlib.MonitorEvent) -> None:
    # Recebe TODOS os eventos.
    print(f"[{event.kind.value}] {event.monitor} (timestamp={event.timestamp:.3f})")
    if event.previous is not None:
        print(f"    antes: {event.previous}")


def ao_conectar(event: monitorlib.MonitorEvent) -> None:
    # Recebe, além do callback genérico, os eventos de conexão.
    print(f"    monitor conectado: {event.monitor.name}")


with monitorlib.watch(
    callback=registrar_evento,
    on_connect=ao_conectar,
    interval=0.25,
) as watcher:
    print("Monitorando... pressione Ctrl+C para sair.")
    try:
        while watcher.is_running:
            time.sleep(0.25)
    except KeyboardInterrupt:
        print("Encerrando...")
# Ao sair do bloco `with`, o watcher é parado automaticamente.
```

### Como a detecção funciona

- O watcher obtém um snapshot real dos monitores a cada `interval` segundos (a mesma enumeração usada por `get_monitors()`) e o compara com o snapshot anterior.
- Os monitores são identificados entre snapshots pelo `device_name`.
- Um monitor que aparece gera `CONNECTED`; um que desaparece gera `DISCONNECTED`.
- Se `width` ou `height` mudou, gera `RESOLUTION_CHANGED`.
- Se `name`, posição (`x`/`y`), `primary` ou `refresh_rate` mudou, gera `CONFIGURATION_CHANGED`.
- Os dois eventos de mudança podem ser emitidos para o mesmo monitor na mesma verificação.

| Evento (`kind`) | `event.monitor` | `event.previous` |
| --- | --- | --- |
| `CONNECTED` | O novo monitor. | `None` |
| `DISCONNECTED` | O último estado conhecido do monitor. | `None` |
| `RESOLUTION_CHANGED` | O novo estado. | O estado anterior. |
| `CONFIGURATION_CHANGED` | O novo estado. | O estado anterior. |

### Latência, `interval` e encerramento

- **Latência:** uma mudança é percebida em até cerca de `interval` segundos após ocorrer (mais o tempo de processamento da verificação). O padrão é `0.5` s; valores menores detectam mais rápido, ao custo de mais consultas ao sistema.
- **Sem event loop de GUI:** o monitoramento não exige nem trata laços de eventos de interface gráfica; funciona em scripts de console, serviços e testes.
- **Vários eventos por mudança:** uma mesma mudança física pode gerar mais de um evento, e estados transitórios de hot-plug podem produzir eventos extras de conexão/desconexão por breves instantes.
- **Parada:** `watcher.stop()` solicita a parada e aguarda a thread encerrar (padrão: até 5 s). É idempotente e pode ser chamado de dentro de um callback com segurança. Com `with monitorlib.watch(...) as watcher:`, a parada ocorre ao sair do bloco.
- **Espera:** `watcher.join(timeout=None)` aguarda a thread terminar; `watcher.is_running` indica se o watcher está em execução.
- **Erros:** exceções em callbacks e falhas de leitura são registradas no logger `monitorlib.core` e o watcher continua ativo (veja [Tratamento de erros](#tratamento-de-erros)).

## Limitações

O MonitorLib expõe apenas o que o Windows informa, sem inventar dados. As limitações abaixo são importantes para usar a API corretamente.

- **IDs não são identificadores permanentes de hardware.** O `id` de um monitor é a posição `1..N` dele no snapshot ordenado atual (primário primeiro, depois por `x`, `y`, `name` e `device_name`). Adicionar ou remover um monitor, ou mudar qual é o primário, pode renumerar os IDs. Para reconhecer o mesmo monitor entre snapshots e eventos, use `device_name` (atributo de `Monitor`, oculto em `repr()`/`str()`).
- **O nome vem do Windows.** `name` é obtido de `EnumDisplayDevices` (driver/EDID). Pode ser uma string genérica como `"Generic PnP Monitor"` ou um caminho de dispositivo como fallback quando o driver não informa nada. O MonitorLib não inventa nomes de modelo.
- **A taxa de atualização vem do modo atual.** `refresh_rate` é obtido de `EnumDisplaySettings` para o modo de exibição atual e pode ser `None` quando o Windows não informa um valor válido. Monitores virtuais ou remotos podem relatar valores como 64 Hz ou não relatar nada.
- **DPI awareness é um estado do processo.** As coordenadas, larguras e alturas são obtidas depois que o MonitorLib tenta, na melhor das hipóteses, habilitar o DPI awareness por monitor (PerMonitorV2, com fallbacks). Como esse ajuste é global para o processo, se o aplicativo hospedeiro já escolheu outro modo de DPI awareness, os valores em pixels relatados seguem o modo já escolhido. Além disso, o DPI awareness não pode ser alterado de forma confiável depois que janelas já foram criadas.
- **Tela virtual é só a caixa delimitadora.** `virtual_screen()` calcula a caixa delimitadora dos retângulos de todos os monitores atuais. O desktop virtual pode ter origem negativa, mas a função retorna apenas largura e altura totais, não a origem.
- **O monitoramento é baseado em polling.** A latência é de até cerca de `interval` segundos; o watcher não exige nem manipula event loops de GUI; uma mesma mudança física pode gerar múltiplos eventos; e estados transitórios de hot-plug podem produzir eventos extras de conexão/desconexão por breves instantes.
- **Somente o backend Windows existe hoje.** Em Linux e macOS, as consultas levantam `MonitorDetectionError`. Novos backends podem ser adicionados de forma isolada atrás do protocolo `MonitorBackend` (veja [Arquitetura interna](#arquitetura-interna)).
- **Acesso à configuração de exibição.** Usuários padrão conseguem normalmente consultar a configuração de exibição; se o sistema operacional ou a sessão negar acesso, uma `MonitorDetectionError` é levantada.
- **Sessões RDP/remotas e drivers de exibição virtuais** podem expor nomes, taxas ou resoluções diferentes dos monitores físicos.

## Arquitetura interna

```text
monitorlib/                        # raiz do projeto
├── LICENSE
├── README.md
├── pyproject.toml
├── requirements.txt
├── examples/
│   ├── basic.py
│   ├── multiple_monitors.py
│   └── monitor_information.py
├── monitorlib/                    # pacote importável
│   ├── __init__.py
│   ├── core.py
│   ├── detection.py
│   ├── geometry.py
│   ├── models.py
│   ├── py.typed
│   └── windows.py
└── tests/
    ├── test_core.py
    ├── test_detection.py
    └── test_geometry.py
```

| Módulo | Responsabilidade |
| --- | --- |
| `__init__.py` | Exportações públicas do pacote: `__version__`, funções de consulta e monitoramento, `MonitorWatcher`, `Monitor`, `MonitorEvent`, `MonitorEventType` e as exceções. |
| `core.py` | Funções públicas de consulta (`get_monitors`, `count`, `primary`, `names`, `get_monitor`, `resolution`, `width`, `height`, `refresh_rate`, `is_primary`, `position`, `geometry`, `virtual_screen`), além de `MonitorWatcher` e `watch()`. |
| `detection.py` | Protocolo de backend e despacho por plataforma, construção do snapshot ordenado com atribuição de IDs a partir dos `RawMonitor`, empacotamento de erros como `MonitorDetectionError` e `diff_monitors`, que compara snapshots e gera os eventos. |
| `geometry.py` | Ajudantes puros de geometria (sem chamadas ao sistema): retângulo (`Rect`), caixa delimitadora (`bounding_box`, `monitors_bounding_box`) e posição relativa entre monitores (`relative_position`). |
| `models.py` | Exceções (`MonitorLibError`, `MonitorDetectionError`, `MonitorNotFoundError`) e modelos de dados: `Monitor`, `MonitorEvent`, `MonitorEventType` e `RawMonitor`. |
| `windows.py` | Backend Windows (`WindowsBackend`): chamadas `ctypes` às APIs nativas do Windows (`EnumDisplayMonitors`, `GetMonitorInfoW`, `EnumDisplayDevicesW`, `EnumDisplaySettingsW`) para enumerar monitores, obter nomes, DPI awareness e taxa de atualização. |
| `py.typed` | Marcador PEP 561 que indica que o pacote fornece anotações de tipo inline para verificadores de tipos. |

Fluxo resumido de uma consulta:

1. O backend (em `windows.py`) retorna uma lista de `RawMonitor` — os dados brutos de cada monitor.
2. `detection.py` transforma esses dados em um snapshot ordenado de `Monitor`, com IDs `1..N` atribuídos após a ordenação.
3. `core.py` expõe o snapshot por meio das funções públicas; no monitoramento, cada snapshot novo é comparado ao anterior por `diff_monitors` para produzir `MonitorEvent`.

**Backends futuros.** Novos backends devem implementar o protocolo `MonitorBackend` (definido em `monitorlib.detection`), cujo método é `list_monitors() -> list[RawMonitor]` (com `RawMonitor` definido em `monitorlib.models`):

```python
from typing import Protocol

from monitorlib.models import RawMonitor


class MonitorBackend(Protocol):
    def list_monitors(self) -> list[RawMonitor]: ...
```

O código específico de plataforma fica restrito a `windows.py`; ordenação, IDs, geometria, tratamento de erros e diferenças entre snapshots ficam nas camadas compartilhadas. Hoje o único backend é o do Windows.

## Testes

Pré-requisito: instalar o projeto em modo editável com as ferramentas de desenvolvimento (ou instalar `requirements.txt`):

```powershell
pip install -e ".[dev]"
# alternativa: pip install -r requirements.txt
```

Depois, a partir da raiz do projeto:

```powershell
pytest
```

Arquivos de teste:

- `tests/test_geometry.py` — lógica pura de geometria: retângulos, caixa delimitadora e posições relativas, sem chamadas ao sistema.
- `tests/test_detection.py` — construção de snapshots, ordenação e atribuição de IDs, empacotamento de erros, protocolo de backend e `diff_monitors`; inclui testes de integração com a detecção real, executados no Windows.
- `tests/test_core.py` — funções públicas, validação de `monitor_id` (`TypeError`, `MonitorNotFoundError`), `MonitorWatcher` e `watch()` (início, parada, callbacks, exceções em callbacks e gerenciador de contexto).

Os testes de lógica pura usam dublês de teste controlados (backends simulados) **apenas dentro de `tests/`**. A biblioteca nunca usa mocks em tempo de execução: `get_monitors()`, `watch()` e as demais consultas sempre acessam a configuração real do Windows. Os testes de integração da detecção real rodam em Windows.

## Exemplos

Os scripts em `examples/` usam dados reais, não têm mocks nem interface gráfica, e assumem o pacote instalado (`pip install .` ou `pip install -e .`). Execute-os a partir da raiz do projeto:

| Comando | O que faz |
| --- | --- |
| `python examples/basic.py` | Passa pelas funções principais: `get_monitors()`, `count()`, `primary()`, `names()`, `get_monitor(1)`, `resolution`, `width`, `height`, `refresh_rate`, `position`, `geometry`, `is_primary`, `virtual_screen()` e o laço pelos atributos de `Monitor`. |
| `python examples/multiple_monitors.py` | Lista todos os monitores e, com dois ou mais, mostra a posição relativa de cada um em relação ao primário, o resumo por lado (esquerda, direita, acima, abaixo), a tela virtual e a caixa delimitadora total. Com apenas um monitor, exibe uma mensagem específica. |
| `python examples/monitor_information.py` | Ficha detalhada de cada monitor (ID, nome, `device_name`, resolução, posição, geometria, primário e taxa de atualização) e resumo com a tela virtual. Encerra em seguida. |
| `python examples/monitor_information.py --watch` | Mostra as fichas e depois acompanha eventos de conexão, desconexão, mudança de resolução e mudança de configuração até Ctrl+C, encerrando o watcher com `watcher.stop()` em um bloco `finally`. |
| `python examples/monitor_information.py --help` | Mostra a ajuda e a flag `--watch`. |

Os três scripts tratam erros esperados do MonitorLib (`MonitorLibError`): em vez de um traceback, mostram uma mensagem amigável e encerram com código de saída `1`. Em execução normal, o código de saída é `0`.

## Licença

Distribuído sob a licença **MIT**. Veja o arquivo [LICENSE](LICENSE).

```text
MIT License

Copyright (c) 2026 MonitorLib contributors
```

## Contribuindo

- Relate problemas ou proponha mudanças abrindo uma issue ou um pull request com uma descrição clara do caso e, se possível, um exemplo mínimo.
- Mantenha o projeto sem dependências de runtime e sem bibliotecas de GUI.
- Ao alterar comportamento, adicione ou atualize testes em `tests/` e execute `pytest` a partir da raiz do projeto.
- Para uma nova plataforma, implemente o protocolo `MonitorBackend` (`list_monitors() -> list[RawMonitor]`) e mantenha a lógica pura em `geometry.py` e `detection.py` testável sem o sistema operacional.
- Siga o estilo e a organização do código existente.
