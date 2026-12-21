"""Actions are configured and executed inside Home Assistant."""
from copy import deepcopy

import voluptuous as vol
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.script import Script, async_validate_actions_config

from .const import DOMAIN, SLOTS

ACTION_KEYS = frozenset(key for slot in SLOTS for key in (slot, f'{slot}_long_press'))


def entity_action(entity_id):
    """Map a bare entity ID from older options to its activation service."""
    domain = entity_id.partition('.')[0]
    return domain, 'press' if domain in ('button', 'input_button') else 'turn_on'


def editor_actions(value):
    """Show an existing assignment as an editable action."""
    if isinstance(value, str):
        domain, service = entity_action(value)
        return [{'action': f'{domain}.{service}', 'target': {'entity_id': [value]}}]
    return value or []


async def validate_actions(hass, actions):
    """Keep the original, JSON-safe editor data separate from compiled templates."""
    if not isinstance(actions, list) or not actions:
        raise vol.Invalid('Expected an action sequence')
    sequence = cv.SCRIPT_SCHEMA(deepcopy(actions))
    return await async_validate_actions_config(hass, sequence)


async def run_actions(hass, key, value, context):
    """Only run the assignment stored for this gesture, never a network payload."""
    if isinstance(value, str):
        # Older entries store a bare scene or script ID. Preserve their
        # availability checks and script.turn_on (non-blocking) semantics.
        domain, service = entity_action(value)
        state = hass.states.get(value)
        if state is None or state.state == 'unavailable':
            raise HomeAssistantError('Assigned entity is unavailable')
        await hass.services.async_call(
            domain, service, {'entity_id': value}, blocking=True, context=context
        )
        return

    sequence = await validate_actions(hass, value)
    script = Script(hass, sequence, f'Kitchen Dashboard {key}', DOMAIN, log_exceptions=False)
    try:
        if await script.async_run(context=context) is None:
            raise HomeAssistantError('The button action could not start')
    finally:
        await script.async_unload()
