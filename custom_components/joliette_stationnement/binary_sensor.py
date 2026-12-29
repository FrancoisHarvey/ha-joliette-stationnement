"""Un capteur par zone : « on » = stationnement de nuit permis."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import JolietteConfigEntry, JolietteCoordinator
from .parser import ZONES


async def async_setup_entry(
    hass: HomeAssistant,
    entry: JolietteConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Crée les capteurs."""
    async_add_entities(
        ParkingAllowedSensor(entry.runtime_data, zone) for zone in ZONES
    )


class ParkingAllowedSensor(CoordinatorEntity[JolietteCoordinator], BinarySensorEntity):
    """Stationnement permis dans une zone, pour la nuit en cours ou la prochaine."""

    # Pas de device_class : aucune ne signifie « permis » sans ambiguïté.
    _attr_attribution = "Ville de Joliette"
    _attr_has_entity_name = True

    def __init__(self, coordinator: JolietteCoordinator, zone: str) -> None:
        """Initialise le capteur."""
        super().__init__(coordinator)
        self._zone = zone
        self._attr_translation_key = f"permis_zone_{zone.lower()}"
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{zone.lower()}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="Joliette",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def is_on(self) -> bool | None:
        """Vrai si permis, faux si interdit, None si incertain."""
        return self.coordinator.data[self._zone].allowed

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Nuit concernée, fraîcheur de la carte et raison de l'état."""
        status = self.coordinator.data[self._zone]
        return {
            "raison": status.reason,
            "nuit_du": (status.morning - timedelta(days=1)).isoformat(),
            "nuit_au": status.morning.isoformat(),
            "derniere_mise_a_jour": status.updated.isoformat(),
        }
