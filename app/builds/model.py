"""Build data model shared by import, the profile and later phases."""
from dataclasses import asdict, dataclass, field


@dataclass
class Gem:
    name: str
    level: int | None = None
    quality: int | None = None
    support: bool = False


@dataclass
class SkillGroup:
    label: str = ""
    slot: str = ""
    enabled: bool = True
    gems: list[Gem] = field(default_factory=list)


@dataclass
class BuildItem:
    slot: str
    rarity: str = ""
    name: str = ""
    base: str = ""
    item_level: int | None = None
    implicits: list[str] = field(default_factory=list)
    explicits: list[str] = field(default_factory=list)
    raw: str = ""


@dataclass
class Build:
    name: str = ""
    class_name: str = ""
    ascendancy: str = ""
    level: int | None = None
    main_skill: str = ""
    skills: list[SkillGroup] = field(default_factory=list)
    items: list[BuildItem] = field(default_factory=list)
    tree: dict = field(default_factory=dict)
    stats: dict = field(default_factory=dict)
    requirements: dict = field(default_factory=dict)
    unsupported: list[str] = field(default_factory=list)
    source: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["class"] = data.pop("class_name")
        return data
