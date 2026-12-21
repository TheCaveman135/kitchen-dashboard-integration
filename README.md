# Kitchen Dashboard for Home Assistant

Give each of the three Kitchen Dashboard buttons separate tap and long-press actions. Use Home Assistant's action editor to control lights, switches, fans, media players and other devices. Each gesture can run a sequence of actions.

This repository contains the Home Assistant integration. Dashboard firmware is distributed separately through the display's **Update Firmware** button. Installing this integration does not install or update the display firmware.

## Already using Kitchen Dashboard?

Home Assistant 2026.11 moved community integrations into the built-in [Marketplace](https://www.home-assistant.io/integrations/marketplace/). Existing HACS installations and custom repositories migrate automatically. Keep the existing Kitchen Dashboard entry so your button assignments and styles stay in place.

1. Open [**Settings → Updates**](https://my.home-assistant.io/redirect/updates/) and update **Kitchen Dashboard** to **0.5.0** or newer. Restart Home Assistant. Your existing scene and script assignments remain editable.
2. The display supports long presses on firmware **0.4.0** or newer. If you already have it, the new actions need no display update. Earlier compatible firmware can use the new tap actions.
3. Open **Settings → Devices & services → Kitchen Dashboard → Configure** to set the actions.

If the update is missing, open **Settings → Marketplace** as an administrator and look for Kitchen Dashboard among installed projects. Follow any prompts to connect GitHub. The Marketplace checks custom repositories added by link every 48 hours. For a manual installation, use the [manual update steps](#manual-installation).

## First installation with Marketplace

The built-in Marketplace requires Home Assistant **2026.11** or newer. This integration also supports [manual installation](#manual-installation) on Core **2026.9.2** or newer.

1. As an administrator, open **Settings → Marketplace → Add from link**. Connect GitHub if prompted.
2. Enter `https://github.com/TheCaveman135/kitchen-dashboard-integration` and select **Add**. If asked for the type, select **Integration**.
3. Open **Kitchen Dashboard** and select **Install**. Restart Home Assistant if prompted.
4. Finish setup in the dialog that opens, or go to **Settings → Devices & services → Add integration → Kitchen Dashboard**.
5. Enter the display's IP address or hostname and port **8766**. No pairing key is needed.

If the dashboard still shows its initial **Update Now** screen, finish that update first so its connection service is running.

## Customize the buttons

Open **Settings → Devices & services → Kitchen Dashboard → Configure**. Expand **Custom Button 1**, **2** or **3**.

### Example — control two lights

1. Under **Tap action**, add **Light → Turn on**. Choose the lights over the sink and table as targets and set brightness to 60%.
2. Under **Long-press action**, add **Light → Turn off** and choose those two lights.
3. Save. Tap to turn both lights on at the chosen level, or hold until the outline fills to turn them off.

Use **Light → Toggle** to switch a light on and off with successive taps. You can also add steps, delays, conditions, scenes and scripts. Choose the [Home Assistant action](https://www.home-assistant.io/docs/automation/action/) first, then select compatible targets and settings. Read-only sensors can provide a condition, such as running a light action only when the room is dark.

| Setting | What it does |
| --- | --- |
| Tap action | Add one or more actions. Leave empty to use the local lighting preset. |
| Long-press action | Add independent actions. Leave empty to send only a long-press event. |
| Hold time | Choose 0.4–2 seconds in steps of 0.1 seconds. The default is 0.8 seconds. |
| Long-press animation color and confirmation icon | Choose the outline color and the icon that pulses when the gesture is sent. |
| Button icon, icon color and background color | Customize the button's resting appearance. |

Release early to tap. Keep holding until the outline fills to send the long press once. Releasing afterward does nothing. Slide off the tile before it fills to cancel. The dashboard remembers timing and appearance if Home Assistant disconnects. An amber disconnected icon means the hold could not be sent. Holds never run a local preset.

For automations, each button has separate **press** and **long press** event entities. Existing tap automations keep their original events. Use **Hold Custom Button 1**, **2** or **3** to trigger a long press from Home Assistant. A configured action also runs when the event fires, so avoid assigning the same action a second time through an automation.

The icon picker supports Material Design Icons 7.4.47. Unsupported icons are rejected. The neutral defaults replace untouched older sun/sunset/moon defaults; customized appearances and action assignments are preserved.

## Manual installation

Download `kitchen_dashboard.zip` from the [latest release](https://github.com/TheCaveman135/kitchen-dashboard-integration/releases/latest). For a manual update, back up the current folder first and keep the existing integration entry. Extract the archive's `kitchen_dashboard` folder into your Home Assistant configuration's `custom_components` directory, then restart Home Assistant. The resulting path must be `custom_components/kitchen_dashboard/manifest.json`.

## Connection and offline behavior

The dashboard and Home Assistant must be able to reach each other on your LAN or private VPN. The display listens on port **8766**. Its API is designed for a trusted local network; do not forward this port to the internet. One Home Assistant instance can manage a dashboard at a time.

Action definitions and targets stay in Home Assistant. Anyone who can use the screen can trigger the actions you assign. Avoid targeting the same dashboard's remote controls from its own actions. Long sequences continue in Home Assistant after the display acknowledges the gesture. Reloading the integration stops in-progress sequences.

When disconnected, the display keeps its local power, brightness, color, and lighting preset controls. Missed gestures are never replayed on reconnect. The integration also provides button-press events, remote button activation, a wake-screen button, and connectivity diagnostics.

## Development

The integration tests use an isolated Home Assistant instance and a simulated dashboard. Run them inside the supported Home Assistant Python environment.

```sh
python3 tests/ha/test_integration.py
```

CI runs the integration tests and the [Marketplace repository validator](https://contributors.home-assistant.io/glossary/hacs/). The Marketplace still uses `hacs.json` and `hacs/action`. This repository is added by link, so the workflow skips catalog submission checks for global branding and licensing.

For a release, update `custom_components/kitchen_dashboard/manifest.json`, commit, and publish a matching `vX.Y.Z` GitHub release. The release workflow validates the integration and uploads its installable ZIP. It has no access to dashboard firmware or its update feed.

The supported icon-name catalog comes from Material Design Icons by Pictogrammers. See [third-party notices](THIRD_PARTY.md).
