"""Exemplo com vários monitores (o código também funciona com apenas um).

Uso (com o pacote instalado via ``pip install .`` ou ``pip install -e .``):

    python examples/multiple_monitors.py

Mostra todos os monitores com ID, nome, resolução, posição e indicação de
primário. Quando há dois ou mais monitores, calcula a posição relativa de cada
um em relação ao monitor primário (sem exigir que estejam encostados), a tela
virtual e a caixa delimitadora total. Todos os dados são reais.
"""

from __future__ import annotations

import monitorlib


def formatar_taxa(taxa: int | None) -> str:
    """Devolve um texto legível para a taxa de atualização (Hz)."""
    if taxa is None:
        return "taxa indisponível"
    return f"{taxa} Hz"


def descrever_posicao_relativa(
    monitor: monitorlib.Monitor, primario: monitorlib.Monitor
) -> str:
    """Classifica a posição do monitor em relação ao primário.

    A classificação usa apenas as coordenadas reais: um monitor à direita e
    acima do primário é descrito como "à direita e acima". Não é necessário
    que os monitores sejam adjacentes nem terem o mesmo tamanho.
    """
    dx = monitor.x - primario.x
    dy = monitor.y - primario.y

    if dx == 0 and dy == 0:
        if monitor.primary:
            return "mesma origem do primário (é o próprio primário)"
        return "mesma origem do primário"

    partes: list[str] = []
    if dx < 0:
        partes.append("à esquerda")
    elif dx > 0:
        partes.append("à direita")
    if dy < 0:
        partes.append("acima")
    elif dy > 0:
        partes.append("abaixo")
    return " e ".join(partes) + " do primário"


def main() -> int:
    print("MonitorLib - vários monitores")
    print("=" * 40)

    try:
        monitores = monitorlib.get_monitors()
        primario = monitorlib.primary()
        largura_virtual, altura_virtual = monitorlib.virtual_screen()
    except monitorlib.MonitorLibError as exc:
        print(f"Não foi possível consultar os monitores: {exc}")
        return 1

    total = len(monitores)
    print(f"Monitores detectados: {total}")

    print()
    print("--- Monitores ---")
    for monitor in monitores:
        marca = " [primário]" if monitor.primary else ""
        print(f"#{monitor.id} {monitor.name}{marca}")
        print(f"    resolução: {monitor.width} x {monitor.height} ({formatar_taxa(monitor.refresh_rate)})")
        print(f"    posição..: x={monitor.x}, y={monitor.y}")
        print(f"    geometria: {monitor.bounds}")
        print(f"    primário.: {monitor.primary}")

    if total == 1:
        print()
        print("Há apenas um monitor conectado; não há posições relativas a calcular.")
        print(f"Monitor primário: {primario}")
    else:
        print()
        print("--- Posição relativa ao monitor primário ---")
        print(
            f"Referência: #{primario.id} {primario.name} "
            f"em ({primario.x}, {primario.y})"
        )
        for monitor in monitores:
            dx = monitor.x - primario.x
            dy = monitor.y - primario.y
            descricao = descrever_posicao_relativa(monitor, primario)
            print(f"  #{monitor.id} {monitor.name}: dx={dx:+d}, dy={dy:+d} -> {descricao}")

        # Resumo por lado. Um monitor na diagonal pode aparecer em dois lados.
        lados: dict[str, list[monitorlib.Monitor]] = {
            "esquerda": [],
            "direita": [],
            "acima": [],
            "abaixo": [],
        }
        for monitor in monitores:
            if monitor.x == primario.x and monitor.y == primario.y:
                continue
            if monitor.x < primario.x:
                lados["esquerda"].append(monitor)
            elif monitor.x > primario.x:
                lados["direita"].append(monitor)
            if monitor.y < primario.y:
                lados["acima"].append(monitor)
            elif monitor.y > primario.y:
                lados["abaixo"].append(monitor)

        print()
        print("--- Resumo por lado do primário ---")
        for lado, encontrados in lados.items():
            if encontrados:
                texto = ", ".join(f"#{m.id} {m.name}" for m in encontrados)
            else:
                texto = "(nenhum)"
            print(f"  {lado.capitalize():9s}: {texto}")
        print("  (um monitor na diagonal em relação ao primário aparece em dois lados)")

    min_x = min(m.x for m in monitores)
    min_y = min(m.y for m in monitores)
    max_x = max(m.x + m.width for m in monitores)
    max_y = max(m.y + m.height for m in monitores)

    print()
    print("--- Tela virtual e caixa delimitadora ---")
    print(f"virtual_screen() -> ({largura_virtual}, {altura_virtual})")
    print(f"Dimensões totais: {largura_virtual} x {altura_virtual}")
    print(f"Caixa delimitadora: x de {min_x} a {max_x}, y de {min_y} a {max_y}")
    print(
        "Geometria da caixa: "
        f"(x={min_x}, y={min_y}, largura={max_x - min_x}, altura={max_y - min_y})"
    )
    if min_x < 0 or min_y < 0:
        print(
            "Observação: o conjunto tem coordenadas negativas "
            "(monitores à esquerda ou acima do primário)."
        )
        print("virtual_screen() retorna apenas largura e altura totais, não a origem.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
