"""Wake the dashboard or activate its configured buttons."""
from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError
from .client import CannotConnect
from .const import SLOTS, SLOT_NAMES, DEFAULT_APPEARANCE
from .entity import DashboardEntity

async def async_setup_entry(hass, entry, async_add_entities):
    hub = entry.runtime_data
    async_add_entities([DashboardButton(hub, slot) for slot in (*SLOTS, 'wake')]
                       + [DashboardButton(hub, slot, long_press=True) for slot in SLOTS])

class DashboardButton(DashboardEntity, ButtonEntity):
    def __init__(self, hub, slot, *, long_press=False):
        key = f'hold_{slot}' if long_press else f'activate_{slot}'
        super().__init__(hub, key, long_press=long_press)
        self.slot = slot
        if long_press:
            self._attr_name = 'Hold ' + SLOT_NAMES[slot]
            self._attr_icon = 'mdi:gesture-tap-hold'
            return
        self._attr_name = 'Wake screen' if slot == 'wake' else SLOT_NAMES[slot]
        self._attr_icon = hub.entry.options.get(f'{slot}_icon', DEFAULT_APPEARANCE[slot]['icon']) if slot != 'wake' else 'mdi:monitor'

    async def async_press(self):
        if (self.slot != 'wake' and self._context is not None
                and self._context.id in self.hub.action_contexts):
            raise HomeAssistantError('A dashboard action cannot press its own dashboard buttons')
        try:
            if self.slot == 'wake':
                await self.hub.client.request('wake')
            else:
                await self.hub.client.request('long_press' if self.long_press else 'press', slot=self.slot)
        except CannotConnect as error:
            raise HomeAssistantError(str(error)) from error
