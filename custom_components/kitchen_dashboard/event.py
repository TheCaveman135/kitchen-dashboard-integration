"""Physical scene-button events for automations."""
from homeassistant.components.event import EventEntity, EventDeviceClass
from homeassistant.core import callback
from .const import SLOTS, SLOT_NAMES, DEFAULT_APPEARANCE
from .entity import DashboardEntity

async def async_setup_entry(hass, entry, async_add_entities):
    # Keep the existing event entities tap-only. State-based automations on
    # those entities must never also run for a hold.
    async_add_entities(DashboardPress(entry.runtime_data, slot, kind)
                       for slot in SLOTS for kind in ('press', 'long_press'))

class DashboardPress(DashboardEntity, EventEntity):
    _attr_device_class = EventDeviceClass.BUTTON
    def __init__(self, hub, slot, kind):
        super().__init__(hub, f'{slot}_{kind}', long_press=kind == 'long_press')
        self.slot, self.kind = slot, kind
        self._attr_event_types = [kind]
        self._attr_name = SLOT_NAMES[slot] + (' long press' if self.long_press else ' press')
        self._attr_icon = ('mdi:gesture-tap-hold' if self.long_press else
                           hub.entry.options.get(f'{slot}_icon', DEFAULT_APPEARANCE[slot]['icon']))

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self.hub.listen(self._pressed, presses=True))

    @callback
    def _pressed(self, slot, kind):
        if slot == self.slot and kind == self.kind:
            self._trigger_event(kind)
            self.async_write_ha_state()
