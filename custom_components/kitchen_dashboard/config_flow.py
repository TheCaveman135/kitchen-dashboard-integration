"""Connect a local dashboard and customize its three buttons."""
from __future__ import annotations
import json
from pathlib import Path
import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, OptionsFlowWithReload
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from .actions import ACTION_KEYS, editor_actions, entity_action, validate_actions
from .client import CannotConnect, DashboardClient
from .const import DEFAULT_PORT, DEFAULT_APPEARANCE, DOMAIN, HOLD_DEFAULTS, SLOTS, appearance_options

SUPPORTED_ICONS = frozenset(json.loads(Path(__file__).with_name('supported_icons.json').read_text()))


def connection_schema(defaults=None):
    defaults = defaults or {}
    return vol.Schema({
        vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, '')): str,
        vol.Required(CONF_PORT, default=defaults.get(CONF_PORT, DEFAULT_PORT)): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
    })


async def validate(hass, data):
    host = data[CONF_HOST].strip()
    if not host or any(char in host for char in ('/', '@', ' ', '?', '#')):
        raise CannotConnect('Enter a hostname or IP address without a URL prefix')
    data[CONF_HOST] = host
    client = DashboardClient(async_get_clientsession(hass), host, data[CONF_PORT])
    try:
        return await client.connect()
    finally:
        await client.close()


class KitchenDashboardConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 3

    async def async_step_user(self, user_input=None):
        return await self._connection_step('user', user_input)

    async def async_step_reconfigure(self, user_input=None):
        return await self._connection_step('reconfigure', user_input)

    async def _connection_step(self, step, user_input):
        errors = {}
        entry = self._get_reconfigure_entry() if step == 'reconfigure' else None
        if user_input is not None:
            try:
                info = await validate(self.hass, user_input)
                await self.async_set_unique_id(info['device_id'])
                if entry:
                    if entry.unique_id != info['device_id']:
                        return self.async_abort(reason='wrong_device')
                    return self.async_update_reload_and_abort(entry, data_updates=user_input)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=info.get('name', 'Kitchen Dashboard'), data=user_input)
            except (CannotConnect, ValueError):
                errors['base'] = 'cannot_connect'
        return self.async_show_form(step_id=step, data_schema=connection_schema(entry.data if entry else user_input), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return KitchenDashboardOptionsFlow()


def _button_schema(slot, defaults):
    def field(name):
        key = f'{slot}_{name}'
        return vol.Optional(key, default=defaults[key])

    return vol.Schema({
        vol.Optional(slot): selector.ActionSelector(),
        vol.Optional(f'{slot}_long_press'): selector.ActionSelector(),
        field('hold_seconds'): selector.NumberSelector(selector.NumberSelectorConfig(
            min=0.4, max=2.0, step=0.1, unit_of_measurement='s',
            mode=selector.NumberSelectorMode.SLIDER,
        )),
        field('hold_icon'): selector.IconSelector(),
        field('hold_color'): selector.ColorRGBSelector(),
        field('icon'): selector.IconSelector(),
        field('color'): selector.ColorRGBSelector(),
        field('background'): selector.ColorRGBSelector(),
    })


def _read_options(current, submitted):
    # Keep the original flat storage keys, even though the form is grouped.
    # A cleared selector can be omitted or sent as an empty list.
    options = dict(current)
    for index, slot in enumerate(SLOTS, 1):
        group = f'button_{index}'
        if group in submitted:
            values = submitted[group]
            options.pop(slot, None)
            options.pop(f'{slot}_long_press', None)
        else:
            values = submitted
        keys = [slot, f'{slot}_long_press']
        keys.extend(f'{slot}_{field}' for field in (*DEFAULT_APPEARANCE[slot], *HOLD_DEFAULTS))
        for key in keys:
            if key not in values:
                continue
            if values[key] in (None, '') or (key in ACTION_KEYS and values[key] == []):
                options.pop(key, None)
            elif (key in ACTION_KEYS and isinstance(current.get(key), str)
                  and values[key] == editor_actions(current[key])):
                options[key] = current[key]
            else:
                options[key] = values[key]
    return options


async def _validate_options(hass, options):
    for slot, style in appearance_options(options).items():
        for key in (slot, f'{slot}_long_press'):
            value = options.get(key)
            if value is None:
                continue
            if isinstance(value, str):
                if hass.states.get(value) is None or not hass.services.has_service(*entity_action(value)):
                    return 'invalid_entity'
                continue
            try:
                await validate_actions(hass, value)
            except (vol.Invalid, HomeAssistantError, ValueError, TypeError):
                return 'invalid_action'
        duration = options.get(f'{slot}_hold_seconds', HOLD_DEFAULTS['hold_seconds'])
        if type(duration) not in (int, float) or not 0.4 <= duration <= 2.0:
            return 'invalid_duration'
        for icon in (style['icon'], options.get(f'{slot}_hold_icon', HOLD_DEFAULTS['hold_icon'])):
            if not isinstance(icon, str) or icon not in SUPPORTED_ICONS:
                return 'invalid_icon'
        for rgb in (style['color'], style['background'], options.get(f'{slot}_hold_color', HOLD_DEFAULTS['hold_color'])):
            if not isinstance(rgb, list) or len(rgb) != 3 or any(type(n) is not int or not 0 <= n <= 255 for n in rgb):
                return 'invalid_color'
    return None


class KitchenDashboardOptionsFlow(OptionsFlowWithReload):
    async def async_step_init(self, user_input=None):
        errors = {}
        selected = self.config_entry.options
        if user_input is not None:
            selected = _read_options(selected, user_input)
            error = await _validate_options(self.hass, selected)
            if error is None:
                return self.async_create_entry(title='', data=selected)
            errors['base'] = error

        schema = {}
        defaults = {}
        for index, slot in enumerate(SLOTS, 1):
            group = f'button_{index}'
            fields = {**DEFAULT_APPEARANCE[slot], **HOLD_DEFAULTS}
            values = {f'{slot}_{field}': selected.get(f'{slot}_{field}', value)
                      for field, value in fields.items()}
            for key in (slot, f'{slot}_long_press'):
                values[key] = editor_actions(selected.get(key))
            defaults[group] = values
            schema[vol.Required(group)] = section(
                _button_schema(slot, values), {'collapsed': index != 1 and not errors}
            )
        return self.async_show_form(
            step_id='init', errors=errors,
            data_schema=self.add_suggested_values_to_schema(vol.Schema(schema), defaults),
        )
