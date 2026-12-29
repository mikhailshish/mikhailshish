from dataclasses import dataclass

# Версия правила сохраняется с прогнозом и используется при выводе в интерфейсе.
RULE_VERSION = "grch38-v1"
UNKNOWN = "Не определено"


@dataclass(frozen=True)
class Marker:
    rsid: str
    name: str
    category: str
    contig: str
    pos: int
    ref: str
    alt: str
    # Исходы по числу копий альтернативного аллеля в порядке 0, 1, 2.
    outcomes: tuple[str, str, str]


MARKERS = (
    Marker(
        "rs17822931",
        "Тип ушной серы",
        "ABCC11",
        "chr16",
        48_224_287,
        "C",
        "T",
        ("Влажный тип", "Влажный тип", "Сухой тип"),
    ),
    Marker(
        "rs4988235",
        "Сохранение активности лактазы",
        "MCM6/LCT",
        "chr2",
        135_851_076,
        "G",
        "A",
        (
            "Маркер снижения активности",
            "Маркер сохранения активности",
            "Маркер сохранения активности",
        ),
    ),
)


def interpret(marker: Marker, bases: tuple[str, ...]) -> str:
    if len(bases) != 2 or set(bases) - {marker.ref, marker.alt}:
        return UNKNOWN
    # Число копий ALT служит индексом исхода. Порядок аллелей не влияет на результат.
    return marker.outcomes[bases.count(marker.alt)]
