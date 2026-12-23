"""Linki do usług zewnętrznych (n8n, Nextcloud, Immich...).

Hub ich nie uruchamia, więc nie mają manifestu, limitu ani artefaktów -
to po prostu kafelki prowadzące gdzie indziej. Trzymamy je w config.yaml,
żeby dodanie usługi nie wymagało edycji szablonu.
"""
from __future__ import annotations

from dataclasses import dataclass

from core.config import get_settings


@dataclass
class ServiceLink:
    name: str
    url: str
    desc: str = ""
    tag: str = "link"
    visible: str = "admin"  # domyślnie tylko admin - to zwykle infrastruktura

    def visible_to(self, user) -> bool:
        if self.visible == "all":
            return True
        return bool(getattr(user, "is_admin", False))


def load_links() -> list[ServiceLink]:
    raw = get_settings().raw.get("links") or []
    out = []
    for item in raw:
        if not item or not item.get("url") or not item.get("name"):
            continue
        out.append(
            ServiceLink(
                name=item["name"],
                url=item["url"],
                desc=item.get("desc", ""),
                tag=item.get("tag", "link"),
                visible=item.get("visible", "admin"),
            )
        )
    return out


def links_for(user) -> list[ServiceLink]:
    return [link for link in load_links() if link.visible_to(user)]
