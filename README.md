# Kitchen Dashboard for Home Assistant

Give each of the three Kitchen Dashboard buttons a tap action and a long-press action in Home Assistant. Choose scenes or scripts, set how long to hold each button, and customize its icons and colors.

This repository contains the Home Assistant integration. Dashboard firmware is distributed separately through the display's **Update Firmware** button. Installing this integration does not install or update the display firmware.

## Install with HACS

Requires Home Assistant Core **2026.9.2 or newer**, HACS, and a Kitchen Dashboard with the Home Assistant feature installed.

1. Open **HACS → three-dot menu → Custom repositories**.
2. Paste `https://github.com/TheCaveman135/kitchen-dashboard-integration`.
3. Choose type **Integration**, then **Add**.
4. Find **Kitchen Dashboard** in HACS and download it.
5. Restart Home Assistant.
6. Go to **Settings → Devices & services → Add integration → Kitchen Dashboard**.
7. Enter the dashboard's IP address or hostname and port **8766**. No pairing key is needed.

Use HACS Custom repositories, not the Home Assistant add-on store's repository list. GitHub collaborator access is not required for this public repository.

If the dashboard still shows its initial **Update Now** screen, finish that update first so its connection service is running.

## Customize the buttons

Open **Settings → Devices & services → Kitchen Dashboard → Configure**. Expand **Custom Button 1**, **2** or **3**, make your choices and save. For example, a quick tap can turn on a cooking scene and a hold on the same button can run a cleanup script.

| Setting | What it does |
| --- | --- |
| Tap action | Select a scene or script. Leave it empty to use the local lighting preset. |
| Long-press action | Select a separate scene or script. Leave it empty to send only a long-press event. |
| Hold time | Choose 0.4–2 seconds in steps of 0.1 seconds. The default is 0.8 seconds. |
| Long-press animation color and confirmation icon | Choose the outline color and the icon that pulses when the gesture is sent. |
| Button icon, icon color and background color | Customize the button's resting appearance. |

Release early to tap. Keep holding until the outline fills to send the long press once. Releasing afterward does nothing. Slide off the tile before it fills to cancel. The dashboard remembers timing and appearance if Home Assistant disconnects. An amber disconnected icon means the hold could not be sent. Holds never run a local preset.

For automations, each button has separate **press** and **long press** event entities. Existing tap automations keep their original events. Use **Hold Custom Button 1**, **2** or **3** to trigger a long press from Home Assistant. A configured action also runs when the event fires, so avoid assigning the same action a second time through an automation.

The icon picker supports Material Design Icons 7.4.47. Unsupported icons are rejected. The neutral defaults replace untouched older sun/sunset/moon defaults; customized appearances and action assignments are preserved.

## Updating

Long presses require **0.4.0 or newer on both the display and integration**. Update in either order. Use **HACS** to update Kitchen Dashboard and restart Home Assistant. Use **Update Firmware** on the display to update the dashboard itself. Existing tap actions and styling carry over. The new hold entities stay unavailable until the display supports them.

Already installed manually? Back up Home Assistant, add this repository in HACS, download the integration, and restart. Keep the existing Kitchen Dashboard entry: its identity, button assignments, and appearance options are retained.

## Manual installation

Download `kitchen_dashboard.zip` from the [latest release](https://github.com/TheCaveman135/kitchen-dashboard-integration/releases/latest). Extract its `kitchen_dashboard` folder into your Home Assistant configuration's `custom_components` directory, then restart Home Assistant. The resulting path must be `custom_components/kitchen_dashboard/manifest.json`.

## Connection and offline behavior

The dashboard and Home Assistant must be able to reach each other on your LAN or private VPN. The display listens on port **8766**. Its API is designed for a trusted local network; do not forward this port to the internet. One Home Assistant instance can manage a dashboard at a time.

When disconnected, the display keeps its local power, brightness, color, and lighting preset controls. Home Assistant scene actions are not cached or replayed after reconnecting. The integration also provides button-press events, remote button activation, a wake-screen button, and connectivity diagnostics.

## Development

The integration tests use an isolated Home Assistant instance and a simulated dashboard. Run them inside the supported Home Assistant Python environment.

```sh
python3 tests/ha/test_integration.py
```

CI runs these tests plus the official HACS repository validator. Catalog submission checks for global Home Assistant branding and an open-source license are excluded because this is a custom HACS repository. No listing in the default HACS catalog is claimed.

For a release, update `custom_components/kitchen_dashboard/manifest.json`, commit, and publish a matching `vX.Y.Z` GitHub release. The release workflow validates the integration and uploads its installable ZIP. It has no access to dashboard firmware or its update feed.

The supported icon-name catalog comes from Material Design Icons by Pictogrammers. See [third-party notices](THIRD_PARTY.md).
