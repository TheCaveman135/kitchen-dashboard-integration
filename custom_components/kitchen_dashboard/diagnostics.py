"""Keep action targets, messages, templates and credentials out of diagnostics."""
from homeassistant.components.diagnostics import async_redact_data
from .actions import ACTION_KEYS

async def async_get_config_entry_diagnostics(hass, entry):
    hub = entry.runtime_data
    return {'entry': async_redact_data(entry.as_dict(), {'pairing_key', *ACTION_KEYS}),
            'connected': hub.client.connected, 'device': hub.client.info,
            'state': hub.client.state}
