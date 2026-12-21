"""A Home Assistant integration for the Kitchen Dashboard touchscreen."""
from __future__ import annotations
import asyncio
from collections import deque
from collections.abc import Callable
import logging
import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .actions import run_actions
from .client import CannotConnect, DashboardClient
from .const import DOMAIN, PLATFORMS, SLOTS, appearance_options, long_press_options, migrate_appearance_options

_LOGGER = logging.getLogger(__name__)
# The display expires pending gestures after ten seconds. Longer sequences
# keep running in HA after the display receives an acceptance acknowledgement.
ACK_TIMEOUT = 8

async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if entry.version == 1:
        data = {key: value for key, value in entry.data.items() if key != 'pairing_key'}
        hass.config_entries.async_update_entry(entry, data=data, version=2)
    if entry.version == 2:
        hass.config_entries.async_update_entry(entry, options=migrate_appearance_options(entry.options), version=3)
    return entry.version == 3

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hub = DashboardHub(hass, entry)
    try:
        await hub.connect()
        if hub.client.info['device_id'] != entry.unique_id:
            await hub.client.close()
            raise ConfigEntryNotReady('A different dashboard is at this address; reconfigure the entry')
    except CannotConnect as error:
        raise ConfigEntryNotReady(str(error)) from error
    entry.runtime_data = hub
    await hass.config_entries.async_forward_entry_setups(entry, [Platform(p) for p in PLATFORMS])
    hub.start()
    return True

async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if await hass.config_entries.async_unload_platforms(entry, [Platform(p) for p in PLATFORMS]):
        await entry.runtime_data.stop()
        return True
    return False

class DashboardHub:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry):
        self.hass, self.entry = hass, entry
        self.client = DashboardClient(async_get_clientsession(hass), entry.data[CONF_HOST], entry.data[CONF_PORT])
        self.listeners: set[Callable] = set()
        self.press_listeners: set[Callable] = set()
        self.seen = deque(maxlen=256)
        self.tasks: set[asyncio.Task] = set()
        self.action_contexts: set[str] = set()
        self.runner = None
        self.stopping = False

    @property
    def mapped_slots(self):
        return [slot for slot in SLOTS if self.entry.options.get(slot)]

    async def connect(self):
        options = self.entry.options
        await self.client.connect(self.mapped_slots, appearance_options(options), long_press_options(options))

    @callback
    def listen(self, callback_func, *, presses=False):
        listeners = self.press_listeners if presses else self.listeners
        listeners.add(callback_func)
        return lambda: listeners.discard(callback_func)

    @callback
    def notify(self):
        for listener in list(self.listeners):
            listener()

    def start(self):
        self.runner = self.hass.async_create_background_task(self._run(), 'Kitchen Dashboard connection')

    async def _run(self):
        delay = 1
        while not self.stopping:
            try:
                if not self.client.connected:
                    await self.connect()
                    if self.client.info['device_id'] != self.entry.unique_id:
                        raise CannotConnect('Dashboard identity changed')
                delay = 1
                self.notify()
                await self.client.listen(self._message)
            except (CannotConnect, aiohttp.ClientError, OSError, ValueError, TypeError) as error:
                _LOGGER.debug('Dashboard connection lost: %s', type(error).__name__)
            finally:
                await self.client.close()
                self.notify()
            if not self.stopping:
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30)

    async def _message(self, data):
        if data.get('type') == 'state':
            self.notify()
        elif data.get('type') in ('press', 'long_press'):
            kind = data['type']
            if kind == 'long_press' and not self.client.supports_long_press:
                return
            press_id, slot = data.get('press_id'), data.get('slot')
            if not isinstance(press_id, str) or len(press_id) > 128 or slot not in SLOTS or press_id in self.seen:
                return
            self.seen.append(press_id)
            for listener in list(self.press_listeners):
                listener(slot, kind)
            if data.get('managed') is not True:
                return
            key = slot if kind == 'press' else f'{slot}_long_press'
            task = self.hass.async_create_background_task(
                self._activate(key, press_id), f'Kitchen Dashboard {key}'
            )
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)

    async def _run_assignment(self, key):
        context = Context()
        self.action_contexts.add(context.id)
        try:
            await run_actions(self.hass, key, self.entry.options.get(key), context)
        except Exception as error:
            # A third-party action can raise its own exception with private data.
            _LOGGER.warning('Kitchen Dashboard action %s failed (%s)', key, type(error).__name__)
            return False
        finally:
            self.action_contexts.discard(context.id)
        return True

    async def _activate(self, key, press_id):
        action = self.hass.async_create_background_task(
            self._run_assignment(key), f'Kitchen Dashboard run {key}'
        )
        try:
            done, _ = await asyncio.wait({action}, timeout=ACK_TIMEOUT)
            success = action.result() if done else True
            try:
                await self.client.acknowledge(press_id, success)
            except (aiohttp.ClientError, OSError, RuntimeError):
                pass
            if not done:
                await action
        finally:
            if not action.done():
                action.cancel()
                await asyncio.gather(action, return_exceptions=True)

    async def stop(self):
        self.stopping = True
        if self.runner:
            self.runner.cancel()
            await asyncio.gather(self.runner, return_exceptions=True)
        for task in list(self.tasks):
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        await self.client.close()
