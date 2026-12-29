"""Ajout de l'intégration par l'interface (aucune option)."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import DOMAIN


class JolietteConfigFlow(ConfigFlow, domain=DOMAIN):
    """Simple confirmation ; l'instance unique est imposée par le manifeste."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Demande une confirmation puis crée l'entrée."""
        if user_input is None:
            return self.async_show_form(step_id="user")
        return self.async_create_entry(title="Stationnement Joliette", data={})
