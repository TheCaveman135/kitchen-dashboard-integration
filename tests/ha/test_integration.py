"""Run inside a Home Assistant Python environment; no live devices or HA config used."""
import asyncio
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import uuid
from aiohttp import web
from homeassistant.core import HomeAssistant
from homeassistant import loader
from homeassistant.bootstrap import async_from_config_dict
from homeassistant.config_entries import SOURCE_USER

ROOT = Path(__file__).resolve().parents[2]
TOKEN = 'test-only-key-do-not-use-on-a-device'

class FakeDashboard:
    def __init__(self):
        self.device_id = str(uuid.uuid4())
        self.sockets = []
        self.subscriptions = []
        self.acks = []
        self.commands = []
        self.capabilities = ['long_press']
    async def websocket(self, request):
        ws = web.WebSocketResponse(heartbeat=10)
        await ws.prepare(request)
        self.sockets.append(ws)
        hello = {'type':'hello','protocol':2,'device_id':self.device_id,'name':'Kitchen Dashboard Test',
                 'version':'0.4.0' if self.capabilities else '0.3.10','state':{'sleeping':False,'lights_online':True}}
        if self.capabilities:
            hello['capabilities'] = self.capabilities
        await ws.send_json(hello)
        async for incoming in ws:
            if incoming.type != web.WSMsgType.TEXT: continue
            data = incoming.json()
            self.commands.append(data)
            if data['type']=='subscribe': self.subscriptions.append(data['slots'])
            if data['type']=='action_result': self.acks.append(data)
            if 'id' in data: await ws.send_json({'type':'result','id':data['id'],'success':True})
        return ws
    async def press(self, slot='cooking', press_id='test-press', managed=True, kind='press'):
        for ws in self.sockets:
            if not ws.closed:
                await ws.send_json({'type':kind,'press_id':press_id,'slot':slot,'managed':managed})

class IntegrationTests(unittest.IsolatedAsyncioTestCase):
    temp_dirs = []

    @classmethod
    def tearDownClass(cls):
        # HA's namespace-package importer retains component directories per process.
        for directory in cls.temp_dirs:
            directory.cleanup()

    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.temp_dirs.append(self.temp)
        custom = Path(self.temp.name)/'custom_components'
        custom.mkdir()
        shutil.copytree(ROOT/'custom_components/kitchen_dashboard',custom/'kitchen_dashboard',ignore=shutil.ignore_patterns('__pycache__'))
        self.hass = HomeAssistant(self.temp.name)
        loader.async_setup(self.hass)
        self.hass.config.skip_pip = True
        await async_from_config_dict({'homeassistant':{'name':'Integration test','latitude':0,'longitude':0,'elevation':0,'unit_system':'metric','time_zone':'UTC'}},self.hass)
        self.fake = FakeDashboard()
        application = web.Application()
        application.router.add_get('/',self.fake.websocket)
        self.runner = web.AppRunner(application)
        await self.runner.setup()
        self.site = web.TCPSite(self.runner,'127.0.0.1',0)
        await self.site.start()
        self.port = self.site._server.sockets[0].getsockname()[1]
        self.calls = []
        async def action(call): self.calls.append(call.data['entity_id'])
        self.hass.services.async_register('scene','turn_on',action)
        self.hass.services.async_register('script','turn_on',action)
        self.hass.states.async_set('scene.test_cooking','unknown')
        self.hass.states.async_set('script.test_night','off')

    async def asyncTearDown(self):
        for entry in self.hass.config_entries.async_entries('kitchen_dashboard'):
            await self.hass.config_entries.async_unload(entry.entry_id)
        for ws in self.fake.sockets: await ws.close()
        await self.runner.cleanup()
        await self.hass.async_stop()

    async def setup_entry(self):
        result = await self.hass.config_entries.flow.async_init('kitchen_dashboard',context={'source':SOURCE_USER},data={'host':'127.0.0.1','port':self.port})
        self.assertEqual(result['type'],'create_entry',result)
        self.entry = result['result']
        await self.hass.async_block_till_done()
        self.assertTrue(self.entry.runtime_data.client.connected)
        return self.entry

    async def assign(self, **options):
        result = await self.hass.config_entries.options.async_init(self.entry.entry_id,data=options)
        self.assertEqual(result['type'],'create_entry',result)
        await self.hass.async_block_till_done()
        await asyncio.sleep(.1)

    async def gesture(self, slot, kind, press_id):
        await self.fake.press(slot, press_id, kind=kind)
        async with asyncio.timeout(3):
            while not any(ack['press_id'] == press_id for ack in self.fake.acks):
                await asyncio.sleep(.01)
        return next(ack['success'] for ack in self.fake.acks if ack['press_id'] == press_id)

    async def test_setup_and_device_entities(self):
        await self.setup_entry()
        states = [s for s in self.hass.states.async_all() if 'kitchen_dashboard_test' in s.entity_id]
        self.assertEqual(len(states),16,[(s.entity_id,s.state) for s in states])
        self.assertIn([],self.fake.subscriptions)
        names={s.attributes.get('friendly_name') for s in states}
        for index in (1,2,3):
            self.assertIn(f'Kitchen Dashboard Test Custom Button {index}',names)
            self.assertIn(f'Kitchen Dashboard Test Custom Button {index} press',names)
            self.assertIn(f'Kitchen Dashboard Test Custom Button {index} long press',names)
            self.assertIn(f'Kitchen Dashboard Test Hold Custom Button {index}',names)

    async def test_options_form_groups_and_clears_actions_independently(self):
        from homeassistant.helpers.config_validation import custom_serializer
        from probatio import to_field_list
        await self.setup_entry()
        await self.assign(cooking='scene.test_cooking', evening_icon='mdi:sofa',
                          night_long_press='script.test_night')
        flow = self.hass.config_entries.options
        form = await flow.async_init(self.entry.entry_id)
        groups = to_field_list(form['data_schema'], custom_serializer=custom_serializer)
        self.assertEqual([g['name'] for g in groups], ['button_1', 'button_2', 'button_3'])
        self.assertEqual([g['expanded'] for g in groups], [True, False, False])
        values = {}
        for slot, group in zip(('cooking','evening','night'), groups, strict=True):
            fields = {field['name']:field for field in group['schema']}
            self.assertEqual(len(fields), 8)
            self.assertEqual(fields[slot + '_hold_seconds']['default'], .8)
            for key in (slot, slot + '_long_press'):
                self.assertIn('action', fields[key]['selector'])
            values[group['name']] = {key: field['description']['suggested_value']
                                     for key, field in fields.items() if 'description' in field}
        self.assertEqual(values['button_1']['cooking'],
                         [{'action':'scene.turn_on', 'target':{'entity_id':['scene.test_cooking']}}])
        self.assertEqual(values['button_3'].pop('night_long_press'),
                         [{'action':'script.turn_on', 'target':{'entity_id':['script.test_night']}}])
        hold = [{'action':'light.turn_on','target':{'entity_id':'light.worktop'},
                 'data':{'brightness_pct':65}}]
        values['button_1'].update(cooking_long_press=hold, cooking_hold_seconds=1.3,
                                  cooking_hold_color=[255,170,10], cooking_hold_icon='mdi:sofa')
        result = await flow.async_configure(form['flow_id'], user_input=values)
        self.assertEqual(result['type'], 'create_entry', result)
        await self.hass.async_block_till_done()
        self.assertEqual(self.entry.options['cooking'], 'scene.test_cooking')
        self.assertEqual(self.entry.options['evening_icon'], 'mdi:sofa')
        self.assertEqual(self.entry.options['cooking_long_press'], hold)
        self.assertNotIn('night_long_press', self.entry.options)
        sub = [c for c in self.fake.commands if c['type']=='subscribe'][-1]
        self.assertEqual(sub['long_press']['cooking'], {
            'duration_ms':1300, 'managed':True, 'icon':'mdi:sofa', 'color':[255,170,10]})
        self.assertFalse(sub['long_press']['night']['managed'])
        self.assertNotIn('script.test_night', json.dumps(sub))
        self.assertNotIn('scene.test_cooking', json.dumps(sub))
        self.assertNotIn('light.worktop', json.dumps(sub))

    async def test_invalid_long_press_options_are_rejected(self):
        await self.setup_entry()
        for key, value, error in [
            ('long_press', 'scene.missing', 'invalid_entity'),
            ('long_press', 'light.invalid', 'invalid_entity'),
            ('hold_color', [0, 256, 0], 'invalid_color'),
            ('hold_seconds', .3, 'invalid_duration'),
            ('hold_seconds', 2.1, 'invalid_duration'),
            ('hold_icon', 'mdi:invalid-kitchen-icon', 'invalid_icon'),
        ]:
            result = await self.hass.config_entries.options.async_init(
                self.entry.entry_id, data={'evening_' + key: value})
            self.assertEqual(result['type'], 'form')
            self.assertEqual(result['errors']['base'], error)
            self.hass.config_entries.options.async_abort(result['flow_id'])

    async def test_all_long_presses_run_once_and_leave_tap_events_alone(self):
        await self.setup_entry()
        await self.assign(cooking='scene.test_cooking', cooking_long_press='script.test_night',
                          evening_long_press='scene.test_cooking', night_long_press='script.test_night')
        self.assertEqual(self.fake.subscriptions[-1], ['cooking'])
        for slot in ('cooking','evening','night'):
            for _ in range(2):
                await self.fake.press(slot, 'hold-' + slot, kind='long_press')
        await asyncio.sleep(.15)
        await self.hass.async_block_till_done()
        self.assertEqual(self.calls, ['script.test_night','scene.test_cooking','script.test_night'])
        self.assertEqual(len(self.fake.acks), 3)
        events = [s for s in self.hass.states.async_all('event') if s.attributes.get('event_type')]
        self.assertEqual(len(events), 3)
        self.assertTrue(all(s.attributes['event_type'] == 'long_press' for s in events))
        await self.fake.press()
        await asyncio.sleep(.1)
        self.assertEqual(self.calls[-1], 'scene.test_cooking')
        self.assertEqual(len(self.calls), 4)

    async def test_event_only_and_failed_hold_never_run_tap(self):
        await self.setup_entry()
        await self.assign(cooking='scene.test_cooking', night='scene.test_cooking',
                          night_long_press='script.test_night')
        self.hass.states.async_remove('script.test_night')
        await self.fake.press(managed=False, kind='long_press')
        await self.fake.press('night', 'failed', kind='long_press')
        await asyncio.sleep(.1)
        self.assertFalse(self.calls)
        self.assertEqual([(a['press_id'],a['success']) for a in self.fake.acks], [('failed',False)])
        events = [s for s in self.hass.states.async_all('event') if s.attributes.get('event_type')=='long_press']
        self.assertEqual(len(events), 2)
        self.assertFalse(any(c['type']=='press' for c in self.fake.commands))

    async def test_old_firmware_then_upgrade_enables_remote_holds(self):
        self.fake.capabilities = []
        await self.setup_entry()
        await self.assign(cooking='scene.test_cooking', cooking_long_press='script.test_night',
                          cooking_hold_seconds=.4, night_hold_seconds=2)
        self.assertFalse(any('long_press' in c for c in self.fake.commands))
        remote = 'button.kitchen_dashboard_test_hold_custom_button_1'
        event = 'event.kitchen_dashboard_test_custom_button_1_long_press'
        self.assertEqual(self.hass.states.get(remote).state,'unavailable')
        self.assertEqual(self.hass.states.get(event).state,'unavailable')
        await self.fake.press()
        await asyncio.sleep(.1)
        self.fake.capabilities = ['long_press']
        for ws in self.fake.sockets:
            await ws.close()
        await asyncio.sleep(1.4)
        self.assertEqual(self.calls, ['scene.test_cooking'])
        self.assertNotEqual(self.hass.states.get(remote).state,'unavailable')
        self.assertNotEqual(self.hass.states.get(event).state,'unavailable')
        holds = [c for c in self.fake.commands if c['type']=='subscribe'][-1]['long_press']
        self.assertEqual(holds['cooking']['duration_ms'], 400)
        self.assertEqual(holds['night']['duration_ms'], 2000)
        await self.hass.services.async_call('button','press',{'entity_id':remote},blocking=True)
        self.assertEqual(self.fake.commands[-1]['type'], 'long_press')
        self.assertEqual(self.fake.commands[-1]['slot'], 'cooking')

    async def test_keyless_setup_form_and_entry(self):
        result = await self.hass.config_entries.flow.async_init('kitchen_dashboard',context={'source':SOURCE_USER})
        fields = {str(key) for key in result['data_schema'].schema}
        self.assertEqual(fields, {'host', 'port'})
        await self.setup_entry()
        self.assertNotIn('pairing_key', self.entry.data)
        self.assertFalse(any(c['type'] == 'auth' for c in self.fake.commands))

    async def test_legacy_entry_migrates_and_keeps_assignments(self):
        await self.setup_entry()
        await self.assign(cooking='scene.test_cooking')
        await self.hass.config_entries.async_unload(self.entry.entry_id)
        self.hass.config_entries.async_update_entry(self.entry, version=1, data={**self.entry.data, 'pairing_key': TOKEN})
        self.assertTrue(await self.hass.config_entries.async_setup(self.entry.entry_id))
        self.assertEqual(self.entry.version, 3)
        self.assertNotIn('pairing_key', self.entry.data)
        self.assertEqual(self.entry.options['cooking'], 'scene.test_cooking')

    async def test_old_saved_defaults_migrate_without_changing_custom_button_or_action(self):
        from custom_components.kitchen_dashboard.const import LEGACY_APPEARANCE
        await self.setup_entry()
        await self.hass.config_entries.async_unload(self.entry.entry_id)
        options = {f'{slot}_{field}': value for slot, style in LEGACY_APPEARANCE.items() for field, value in style.items()}
        options.update(cooking='scene.test_cooking', evening_icon='mdi:sofa', evening_color=[10,200,140])
        self.hass.config_entries.async_update_entry(self.entry, version=2, options=options)
        self.assertTrue(await self.hass.config_entries.async_setup(self.entry.entry_id))
        self.assertEqual(self.entry.version, 3)
        self.assertEqual(self.entry.options['cooking_icon'], 'mdi:numeric-1-circle-outline')
        self.assertEqual(self.entry.options['night_icon'], 'mdi:numeric-3-circle-outline')
        self.assertEqual(self.entry.options['cooking_color'], [216,216,216])
        self.assertEqual(self.entry.options['cooking'], 'scene.test_cooking')
        self.assertEqual(self.entry.options['evening_icon'], 'mdi:sofa')
        self.assertEqual(self.entry.options['evening_color'], [10,200,140])
        self.assertEqual(self.entry.options['evening_background'], options['evening_background'])

    async def test_icon_and_colors_sent_on_setup_and_reconnect(self):
        await self.setup_entry()
        await self.assign(cooking_icon='mdi:chef-hat', cooking_color=[20,220,130], cooking_background=[12,30,55])
        expected = {'icon':'mdi:chef-hat', 'color':[20,220,130], 'background':[12,30,55]}
        subs = [c for c in self.fake.commands if c['type']=='subscribe']
        self.assertEqual(subs[-1]['appearance']['cooking'], expected)
        for ws in self.fake.sockets: await ws.close()
        await asyncio.sleep(1.4)
        subs = [c for c in self.fake.commands if c['type']=='subscribe']
        self.assertEqual(subs[-1]['appearance']['cooking'], expected)

    async def test_unknown_icon_is_rejected(self):
        await self.setup_entry()
        result=await self.hass.config_entries.options.async_init(self.entry.entry_id,data={'night_icon':'mdi:unknown-unsupported-icon'})
        self.assertEqual(result['type'],'form')
        self.assertEqual(result['errors']['base'],'invalid_icon')

    async def test_options_route_scene_once_and_script(self):
        await self.setup_entry()
        await self.assign(cooking='scene.test_cooking',night='script.test_night')
        self.assertIn(['cooking','night'],self.fake.subscriptions)
        await self.fake.press()
        await self.fake.press()
        await self.fake.press('night','second-press')
        await asyncio.sleep(.2)
        await self.hass.async_block_till_done()
        self.assertEqual(self.calls,['scene.test_cooking','script.test_night'])
        self.assertEqual(len(self.fake.acks),2)
        self.assertTrue(all(a['success'] for a in self.fake.acks))
        events=[s for s in self.hass.states.async_all('event') if s.attributes.get('event_type')=='press']
        self.assertEqual(len(events),2)

    async def test_local_press_reports_event_without_calling_ha_action(self):
        await self.setup_entry()
        await self.fake.press(managed=False)
        await asyncio.sleep(.1)
        self.assertEqual(self.calls,[])
        events=[s for s in self.hass.states.async_all('event') if s.attributes.get('event_type')=='press']
        self.assertEqual(len(events),1)

    async def test_basic_entity_assignment_uses_available_activation_service(self):
        await self.setup_entry()
        self.hass.states.async_set('light.other','off')
        async def activate(call):
            self.calls.append((call.domain, call.service, call.data['entity_id']))
        self.hass.services.async_register('light', 'turn_on', activate)
        self.hass.services.async_register('input_button', 'press', activate)
        self.hass.states.async_set('input_button.test','unknown')
        await self.assign(cooking='light.other', cooking_long_press='input_button.test')
        self.assertTrue(await self.gesture('cooking','press','lamp'))
        self.assertTrue(await self.gesture('cooking','long_press','helper'))
        self.assertEqual(self.calls, [('light','turn_on','light.other'),
                                      ('input_button','press','input_button.test')])
        self.hass.states.async_set('sensor.other','20')
        result=await self.hass.config_entries.options.async_init(self.entry.entry_id,data={'cooking':'sensor.other'})
        self.assertEqual(result['type'],'form')
        self.assertEqual(result['errors']['base'],'invalid_entity')

    async def test_action_editor_runs_all_six_assignments_and_keeps_targets_local(self):
        await self.setup_entry()
        calls = []
        async def record(call):
            calls.append((f'{call.domain}.{call.service}', dict(call.data)))
        choices = [
            ('light.turn_on', ['light.worktop','light.sink'], {'brightness_pct': 65}),
            ('light.turn_off', ['light.worktop'], {'transition': 2}),
            ('switch.toggle', ['switch.plug'], {}),
            ('fan.set_percentage', ['fan.office'], {'percentage': 30}),
            ('media_player.volume_set', ['media_player.speaker'], {'volume_level': .35}),
            ('cover.open_cover', ['cover.blind'], {}),
        ]
        flow = self.hass.config_entries.options
        form = await flow.async_init(self.entry.entry_id)
        groups, gestures = {}, []
        for index, (action, entities, data) in enumerate(choices):
            domain, service = action.split('.')
            self.hass.services.async_register(domain, service, record)
            for entity in entities:
                self.hass.states.async_set(entity, 'off')
            slot = ('cooking','evening','night')[index // 2]
            kind = 'long_press' if index % 2 else 'press'
            key = f'{slot}_long_press' if index % 2 else slot
            group = groups.setdefault(f'button_{index // 2 + 1}', {})
            group[key] = [{'action': action, 'target': {'entity_id': entities}, 'data': data}]
            gestures.append((slot, kind))
        result = await flow.async_configure(form['flow_id'], user_input=groups)
        self.assertEqual(result['type'], 'create_entry', result)
        await self.hass.async_block_till_done()
        self.assertFalse(calls, 'Saving actions must never run them')
        self.assertEqual(self.fake.subscriptions[-1], ['cooking','evening','night'])
        for index, (slot, kind) in enumerate(gestures):
            self.assertTrue(await self.gesture(slot, kind, str(index)))
        self.assertEqual(calls, [(action, {**data, 'entity_id': entities})
                                 for action, entities, data in choices])
        self.assertNotIn('light.worktop', json.dumps(self.fake.commands))
        from custom_components.kitchen_dashboard.diagnostics import async_get_config_entry_diagnostics
        diagnostics = await async_get_config_entry_diagnostics(self.hass, self.entry)
        self.assertNotIn('light.worktop', json.dumps(diagnostics, default=str))
        self.assertNotIn('media_player.volume_set', json.dumps(diagnostics, default=str))

    async def test_action_sequence_templates_delays_duplicates_and_clearing(self):
        await self.setup_entry()
        output = []
        async def record(call):
            output.append(dict(call.data))
        self.hass.services.async_register('notify', 'kitchen', record)
        sequence = [
            {'action':'notify.kitchen','data':{'message':"{{ states('sensor.caption') }}"}},
            {'delay': {'milliseconds': 40}},
            {'action':'notify.kitchen','data':{'message':'finished'}},
        ]
        self.hass.states.async_set('sensor.caption', 'first')
        await self.assign(evening=sequence, evening_long_press=sequence)
        self.assertEqual(self.entry.options['evening'], sequence)
        json.dumps(dict(self.entry.options))
        self.hass.states.async_set('sensor.caption', 'second')
        await self.fake.press('evening', 'once', kind='long_press')
        self.assertTrue(await self.gesture('evening','long_press','once'))
        self.assertEqual(output, [{'message':'second'}, {'message':'finished'}])
        self.assertEqual(len(self.fake.acks), 1)
        await self.assign(evening=[], evening_long_press=[])
        self.assertNotIn('evening', self.entry.options)
        self.assertNotIn('evening_long_press', self.entry.options)
        sub = [c for c in self.fake.commands if c['type']=='subscribe'][-1]
        self.assertFalse(sub['slots'])
        self.assertFalse(sub['long_press']['evening']['managed'])

    async def test_read_only_sensor_can_control_a_branch_and_targets_survive_reload(self):
        await self.setup_entry()
        calls = []
        async def turn_on(call):
            calls.append(dict(call.data))
        self.hass.services.async_register('light', 'turn_on', turn_on)
        sequence = [{'if': [{'condition':'state', 'entity_id':'binary_sensor.dark', 'state':'on'}],
                     'then': [{'action':'light.turn_on','target':{'area_id':'kitchen'},
                               'data':{'brightness_pct':40}}]}]
        self.hass.states.async_set('binary_sensor.dark', 'off')
        await self.assign(night_long_press=sequence)
        self.assertTrue(await self.gesture('night','long_press','day'))
        self.assertFalse(calls)
        await self.hass.config_entries.async_reload(self.entry.entry_id)
        self.hass.states.async_set('binary_sensor.dark', 'on')
        self.assertTrue(await self.gesture('night','long_press','night'))
        self.assertEqual(calls, [{'area_id':['kitchen'],'brightness_pct':40}])
        self.assertEqual(self.entry.options['night_long_press'], sequence)

    async def test_bad_actions_are_rejected_and_missing_services_fail_without_replay(self):
        await self.setup_entry()
        for value in ([{'action':'broken'}], [{'nonsense':1}], [3], {'wrong':True}):
            result = await self.hass.config_entries.options.async_init(
                self.entry.entry_id, data={'night_long_press':value})
            self.assertEqual(result['errors']['base'], 'invalid_action')
            self.hass.config_entries.options.async_abort(result['flow_id'])
        await self.assign(night='scene.test_cooking', night_long_press=[{'action':'missing.test'}])
        self.assertFalse(await self.gesture('night','long_press','unknown'))
        self.assertFalse(self.calls)
        self.assertEqual(len(self.fake.acks), 1)

    async def test_long_sequence_acknowledged_once_and_stopped_on_unload(self):
        await self.setup_entry()
        started, finish, completed = asyncio.Event(), asyncio.Event(), asyncio.Event()
        async def slow(call):
            started.set()
            await finish.wait()
            completed.set()
        self.hass.services.async_register('test', 'slow', slow)
        await self.assign(cooking=[{'action':'test.slow'}])
        with patch('custom_components.kitchen_dashboard.ACK_TIMEOUT', .1):
            self.assertTrue(await self.gesture('cooking','press','long'))
            self.assertTrue(started.is_set())
            self.assertFalse(completed.is_set())
            finish.set()
            await asyncio.wait_for(completed.wait(), 2)
        await self.assign(cooking=[{'delay':10},{'action':'test.slow'}])
        started.clear()
        hub = self.entry.runtime_data
        await self.fake.press('cooking', 'cancel')
        async with asyncio.timeout(2):
            while not hub.action_contexts:
                await asyncio.sleep(.01)
        await self.hass.config_entries.async_reload(self.entry.entry_id)
        self.assertFalse(hub.action_contexts)
        self.assertFalse(started.is_set())
        self.assertEqual(len(self.fake.acks), 1)

    async def test_button_cannot_trigger_itself_through_its_action(self):
        await self.setup_entry()
        await self.assign(cooking=[{'action':'button.press', 'target':{
            'entity_id':'button.kitchen_dashboard_test_custom_button_1'}}])
        self.assertFalse(await self.gesture('cooking','press','loop'))
        self.assertFalse(any(c['type']=='press' for c in self.fake.commands))

    async def test_missing_scene_failure_and_no_local_replay_command(self):
        await self.setup_entry()
        await self.assign(cooking='scene.test_cooking')
        self.hass.states.async_remove('scene.test_cooking')
        await self.fake.press()
        await asyncio.sleep(.1)
        self.assertFalse(self.fake.acks[-1]['success'])
        self.assertEqual(self.calls,[])
        self.assertFalse(any(c['type']=='press' for c in self.fake.commands))

    async def test_reconnect_resubscribes_without_replaying_press(self):
        await self.setup_entry()
        await self.assign(cooking='scene.test_cooking')
        await self.fake.press(); await asyncio.sleep(.1)
        for ws in self.fake.sockets: await ws.close()
        await asyncio.sleep(1.4)
        self.assertTrue(self.entry.runtime_data.client.connected)
        self.assertEqual(self.calls,['scene.test_cooking'])
        self.assertGreaterEqual(len(self.fake.subscriptions),3)

    async def test_diagnostics_redact_pairing_key(self):
        await self.setup_entry()
        from custom_components.kitchen_dashboard.diagnostics import async_get_config_entry_diagnostics
        data=await async_get_config_entry_diagnostics(self.hass,self.entry)
        self.assertNotIn(TOKEN,json.dumps(data,default=str))

if __name__=='__main__':
    unittest.main(verbosity=2)
