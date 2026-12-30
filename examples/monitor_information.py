"""Ficha detalhada dos monitores conectados (MonitorLib).

Uso (com o pacote instalado via ``pip install .`` ou ``pip install -e .``):

    python examples/monitor_information.py
    python examples/monitor_information.py --watch
    python examples/monitor_information.py --help

Sem ``--watch``, imprime a ficha de cada monitor, um resumo e o tamanho da tela
virtual, e encerra imediatamente. Com ``--watch``, imprime as fichas e depois
acompanha eventos de conexão, desconexão, mudança de resolução e mudança de
configuração até o usuário pressionar Ctrl+C. Todos os dados são reais.
"""

from __future__ import annotations

import argparse
import time

import monitorlib

INTERVALO_PADRAO = 0.5


def criar_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="monitor_information.py",
        description="Exibe uma ficha detalhada de cada monitor conectado ao Windows.",
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help=(
            "depois de exibir as fichas, acompanha eventos de monitoramento "
            "(conexão, desconexão, resolução e configuração) até Ctrl+C"
        ),
    )
    return parser


def formatar_taxa(taxa: int | None) -> str:
    """Devolve um texto legível para a taxa de atualização (Hz)."""
    if taxa is None:
        return "indisponível"
    return f"{taxa} Hz"


def imprimir_ficha(monitor: monitorlib.Monitor) -> None:
    print(f"Monitor #{monitor.id}")
    print(f"  Nome..............: {monitor.name}")
    print(f"  Dispositivo.......: {monitor.device_name}")
    print(f"  Resolução.........: {monitor.width} x {monitor.height}")
    print(f"  Posição...........: ({monitor.x}, {monitor.y})")
    print(f"  Geometria.........: {monitor.bounds}")
    print(f"  Primário..........: {'Sim' if monitor.primary else 'Não'}")
    print(f"  Taxa de atualização: {formatar_taxa(monitor.refresh_rate)}")
    print()


def imprimir_relatorio() -> None:
    monitores = monitorlib.get_monitors()
    primario = monitorlib.primary()
    largura_virtual, altura_virtual = monitorlib.virtual_screen()

    print("MonitorLib - informações detalhadas dos monitores")
    print("=" * 50)
    print(f"Versão: {monitorlib.__version__}")
    print()

    for monitor in monitores:
        imprimir_ficha(monitor)

    print("Resumo")
    print("-" * 50)
    print(f"Monitores detectados: {monitorlib.count()}")
    print(f"IDs do snapshot atual: {[m.id for m in monitores]}")
    print(f"Nomes: {monitorlib.names()}")
    print(f"Monitor primário: {primario}")
    print(
        f"Tela virtual: {largura_virtual} x {altura_virtual} "
        f"(virtual_screen() -> ({largura_virtual}, {altura_virtual}))"
    )
    print()


def ao_conectar(event: monitorlib.MonitorEvent) -> None:
    print(f"[{event.kind.value}] Monitor conectado: {event.monitor}")


def ao_desconectar(event: monitorlib.MonitorEvent) -> None:
    print(f"[{event.kind.value}] Monitor desconectado: {event.monitor}")


def ao_mudar_resolucao(event: monitorlib.MonitorEvent) -> None:
    atual = event.monitor
    anterior = event.previous
    if anterior is None:
        print(f"[{event.kind.value}] Resolução alterada: {atual}")
        return
    print(
        f"[{event.kind.value}] Resolução alterada em {atual.name}: "
        f"{anterior.width}x{anterior.height} -> {atual.width}x{atual.height}"
    )


def ao_mudar_configuracao(event: monitorlib.MonitorEvent) -> None:
    atual = event.monitor
    anterior = event.previous
    print(f"[{event.kind.value}] Configuração alterada: {atual}")
    if anterior is not None:
        print(f"    antes: {anterior}")
        print(f"    agora: {atual}")
        if anterior.refresh_rate != atual.refresh_rate:
            print(
                "    taxa de atualização: "
                f"{formatar_taxa(anterior.refresh_rate)} -> {formatar_taxa(atual.refresh_rate)}"
            )


def acompanhar(intervalo: float = INTERVALO_PADRAO) -> int:
    """Acompanha eventos de monitor até Ctrl+C e encerra o watcher com segurança."""
    print(f"Modo --watch ativo (intervalo de {intervalo} s).")
    print("Aguardando eventos de monitor... pressione Ctrl+C para sair.")

    watcher = monitorlib.watch(
        on_connect=ao_conectar,
        on_disconnect=ao_desconectar,
        on_resolution_change=ao_mudar_resolucao,
        on_configuration_change=ao_mudar_configuracao,
        interval=intervalo,
    )
    try:
        while watcher.is_running:
            time.sleep(0.25)
    except KeyboardInterrupt:
        print()
        print("Ctrl+C recebido; encerrando o monitoramento...")
    finally:
        watcher.stop()

    print("Monitoramento encerrado.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = criar_parser().parse_args(argv)

    try:
        imprimir_relatorio()
    except monitorlib.MonitorLibError as exc:
        print(f"Não foi possível consultar os monitores: {exc}")
        return 1

    if not args.watch:
        return 0

    try:
        return acompanhar()
    except monitorlib.MonitorLibError as exc:
        print(f"Não foi possível iniciar o monitoramento: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
