"""Exemplos básicos da API pública do MonitorLib.

Uso (com o pacote instalado via ``pip install .`` ou ``pip install -e .``):

    python examples/basic.py

O script consulta os monitores reais do Windows e demonstra as funções de
identificação, resolução, posicionamento e os atributos do modelo ``Monitor``.
Nenhum dado é simulado.
"""

from __future__ import annotations

import monitorlib


def formatar_taxa(taxa: int | None) -> str:
    """Devolve um texto legível para a taxa de atualização (Hz)."""
    if taxa is None:
        return "indisponível (o Windows não informou uma taxa válida)"
    return f"{taxa} Hz"


def main() -> int:
    print("MonitorLib - exemplos da API básica")
    print("=" * 40)

    try:
        monitores = monitorlib.get_monitors()
        total = monitorlib.count()
        primario = monitorlib.primary()
        nomes = monitorlib.names()

        print(f"Versão da biblioteca: {monitorlib.__version__}")
        print(f"Monitores detectados: {total}")
        print(f"IDs do snapshot atual: {[m.id for m in monitores]}")
        print(f"Nomes: {nomes}")
        print(f"Monitor primário: {primario}")

        print()
        print("--- Monitor 1 consultado pelas funções por ID ---")
        print(f"resolution(1)   -> {monitorlib.resolution(1)}")
        print(f"width(1)        -> {monitorlib.width(1)}")
        print(f"height(1)       -> {monitorlib.height(1)}")
        print(f"refresh_rate(1) -> {formatar_taxa(monitorlib.refresh_rate(1))}")
        print(f"position(1)     -> {monitorlib.position(1)}")
        print(f"geometry(1)     -> {monitorlib.geometry(1)}")
        print(f"is_primary(1)   -> {monitorlib.is_primary(1)}")

        print()
        print("--- get_monitor(1) ---")
        monitor_um = monitorlib.get_monitor(1)
        print(f"repr: {monitor_um!r}")
        print(f"str.: {monitor_um}")
        print(f"  id.........: {monitor_um.id}")
        print(f"  nome.......: {monitor_um.name}")
        print(f"  resolução..: {monitor_um.resolution[0]} x {monitor_um.resolution[1]}")
        print(f"  posição....: {monitor_um.position}")
        print(f"  limites....: {monitor_um.bounds}")
        print(f"  primário...: {monitor_um.primary}")
        print(f"  taxa.......: {formatar_taxa(monitor_um.refresh_rate)}")

        print()
        print("--- Loop pelos atributos de cada monitor ---")
        for monitor in monitorlib.get_monitors():
            print(
                f"  #{monitor.id} | nome={monitor.name!r} | "
                f"{monitor.width}x{monitor.height} | "
                f"x={monitor.x}, y={monitor.y} | primário={monitor.primary}"
            )

        largura_virtual, altura_virtual = monitorlib.virtual_screen()
        print()
        print("--- Tela virtual ---")
        print(f"virtual_screen() -> ({largura_virtual}, {altura_virtual})")
        print(f"Dimensões totais: {largura_virtual} x {altura_virtual}")

    except monitorlib.MonitorLibError as exc:
        print()
        print(f"Não foi possível consultar os monitores: {exc}")
        print("Verifique se você está em uma sessão interativa do Windows 10/11.")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
