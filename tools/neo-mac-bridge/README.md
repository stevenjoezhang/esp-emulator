# Provision an emulated ESP32 from an iPhone on macOS

NeoBridge exposes the RainMaker Neo Switch provisioning service through
CoreBluetooth. A local Bumble central forwards GATT reads and writes over
ESP-EMU's existing TCP H4 interface. The ESP32 firmware handles the security
session, claiming and network configuration.

## Try it

Use an Apple Silicon Mac with Bluetooth, the Swift compiler and [uv](https://docs.astral.sh/uv/).
From this directory, run the following commands to test without a phone.

```sh
python3 -B test_flash.py
./Run.command --smoke
```

The launcher builds an ad hoc signed app, uses a temporary Python environment
and verifies pinned downloads of ESP-EMU 1.6.0 and the ESP32 Switch image and
ELF from [Neo Launchpad](https://espressif.github.io/esp-rainmaker-neo-firmware/launchpad.toml).
If upstream replaces the files, check the new release before updating hashes.
The smoke test reads the firmware protocol version and lists seven endpoints.
It does not advertise or enroll a device.

1. Run `./Run.command` or double-click it in Finder. Allow Bluetooth access.
2. In ESP RainMaker Home choose Neo and scan the QR code in the Mac window.
   Use a test account. Claiming may consume cloud quota.
3. Select **NeoLab** and enter **NeoLab1234**. These are simulator settings.
   Never enter real Wi-Fi credentials.
4. Close the window to save the emulated flash. The window closes automatically
   after about 28 minutes. The next launch uses the saved network settings.

Run `./Run.command --diagnose` with the app closed to boot saved flash
read-only without a BLE bridge. This connects to the configured cloud and
prints selected status messages until two disconnects or timeout.

## Scope and storage

The example supports one phone and the Neo provisioning service. It mirrors
the 0x2901 descriptions and uses a short PROV_ alias in both the advertisement
and the QR code. It does not implement generic notifications, HCI radio
passthrough or reconnection of multiple clients. Use it in a controlled environment.

An iPhone test reached IP acquisition and firmware provisioning success.
The cloud session subsequently disconnected during subscription. Verify
account binding and remote control separately.

The directory `~/Library/Application Support/ESP-EMU-NeoBridge/esp32-switch-v1/`
contains private device identity and network settings. Keep these files local.
The images are unencrypted. The launcher keeps a previous image and commits
the working image after a clean exit. If a crash leaves `running.bin`, confirm
the emulator has stopped and set the file aside before restarting. Do not run
multiple copies of a registered device.

The controller setup adapts [bumble_test.py](../bumble_test.py) under Apache-2.0.
