# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD (Bumble controller setup)
# SPDX-License-Identifier: Apache-2.0
"""Neo over ESP-EMU H4. JSON lines are private stdin/stdout to the macOS UI."""

import asyncio
import base64
import fcntl
import json
import logging
import os
import re
import socket
import sys
import time
from pathlib import Path

from bumble import hci
from bumble.controller import Controller
from bumble.device import Device, Peer
from bumble.host import Host
from bumble.link import LocalLink
from bumble.transport.tcp_server import open_tcp_server_transport_with_socket

from flash import Flash


def send(**obj):
    try:
        print(json.dumps(obj), flush=True)
    except BrokenPipeError:
        pass


# Adapted from Espressif tools/bumble_test.py (Apache-2.0).
def privacy_ack(self, command):
    result = hci.HCI_GenericReturnParameters(data=b"\0")
    if isinstance(command, hci.HCI_SyncCommand):
        return result
    self.send_hci_packet(
        hci.HCI_Command_Complete_Event(
            num_hci_command_packets=1,
            command_opcode=command.op_code,
            return_parameters=result,
        )
    )


class Radio(Controller):
    pass


for command in (
    "set_privacy_mode",
    "clear_resolving_list",
    "add_device_to_resolving_list",
    "remove_device_from_resolving_list",
):
    name = "on_hci_le_" + command + "_command"
    if not hasattr(Radio, name):
        setattr(Radio, name, privacy_ack)


async def console(proc, qr):
    start = time.monotonic()
    drops = 0
    # Numeric diagnostics and fixed message fragments only.
    markers = (
        b"Connection closed",
        b"Error reading the message",
        b"Error during call to select",
        b"TLS send timed out",
        b"Error reading:",
        b"Cloud setup failed",
        b"Cloud setup successful",
        b"Failed to register",
        b"Failed to subscribe",
        b"Failed to publish",
        b"Failed to send",
        b"Failed to receive",
        b"Failed to report",
        b"Cloud manager not listening",
        b"MQTTRecvFailed",
        b"MQTTSendFailed",
        b"MQTTKeepAliveTimeout",
        b"MQTTServerRefused",
        b"MQTTBadResponse",
        b"MQTTIllegalState",
        b"MQTTNoMemory",
        b"MQTTNoDataAvailable",
        b"Already provisioned",
        b"Reusing the existing key",
        b"MQTT stream subscription failed",
        b"cloud setup",
        b"Failed to get group",
        b"Node Configuration unchanged",
        b"Failed to get node",
        b"Failed to sync",
        b"Connection reset by peer",
        b"publish failed",
        b"Failed to start",
        b"subscribe failed",
        b"disconnecting",
        b"Failed to queue",
    )
    async for line in proc.stdout:
        # Only pass the QR to the local window. Never log raw UART or ATT data.
        match = re.search(rb"QRCODE: (NP:PROV_[^\s|]+\|[^\s|]+\|b)", line)
        if match and not qr.done():
            qr.set_result(match[1].decode())
        if b"Already provisioned" in line and not qr.done():
            qr.set_result(None)
        stamp = f"{time.monotonic() - start:.2f}s"
        ack = re.search(
            rb"Cloud subscribe ack \(main=\d+ sub=\d+\): (SUCCESS|FAILED)", line
        )
        if ack:
            send(status=stamp + " cloud subscription callback " + ack[1].decode())
        for event in (
            b"TLS connection established",
            b"Connected with IP Address",
            b"Already provisioned",
            b"Failed to start listening for cloud events",
            b"Jobs subscribe requested",
            b"Jobs SUBACK failed",
            b"Clean session in use",
            b"Local control started",
        ):
            if event in line:
                send(status=stamp + " " + event.decode())
        if b"MQTT Connection lost" in line:
            drops += 1
            if drops >= 2 and "--diagnose" in sys.argv and proc.returncode is None:
                proc.terminate()
        if (
            b"rmng_" in line
            or b"MQTT" in line
            or b"network_transport" in line
            or b"mqtt" in line
        ):
            parts = [x.decode() for x in markers if x.lower() in line.lower()]
            err = re.search(rb"Error reading: (-?[0-9]{1,7})\b", line)
            if err:
                parts.append(err[1].decode())
            if parts:
                send(status=stamp + " " + " ".join(parts))
        tag = re.search(rb"([EW]) \(\d+\) ([a-zA-Z0-9_-]{1,32}):", line)
        if tag:
            send(status=stamp + " " + " ".join(x.decode() for x in tag.groups()))
        for marker in (
            b"Assisted claiming successful",
            b"Assisted claiming failed",
            b"Assisted claiming was successful",
            b"Attempting to establish MQTT connection",
            b"Provisioning successful",
            b"Got IP",
            b"MQTT connected",
            b"Claim failed",
            b"Provisioning stopped",
            b"Guru Meditation",
            b"Connected to MQTT broker",
            b"MQTT Connection established",
            b"MQTT Connection lost",
            b"MQTT connection failed",
            b"MQTT client did not connect",
            b"Node Configuration reported to cloud",
            b"Failed to report Node Configuration",
            b"Cloud reported node configuration update failed",
            b"MQTT PUBLISH failed",
            b"Challenge-Response handler completed successfully",
            b"TLS handshake failed",
            b"Failed to connect",
            b"MQTT disconnected",
            b"MQTT operation failed",
            b"Failed to verify",
            b"Guru Meditation Error",
            b"Connection refused",
        ):
            if marker.lower() in line.lower():
                send(
                    status=marker.decode()
                    if marker == b"Provisioning stopped"
                    else stamp + " " + marker.decode()
                )


ROOT = Path.home() / "Library/Application Support/ESP-EMU-NeoBridge/esp32-switch-v1"


async def diagnose():
    # Read-only cold boot. Same identity, no physical BLE and no registration.
    with (ROOT / "lock").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        image = ROOT / "switch.bin"
        if (ROOT / "running.bin").exists() or image.stat().st_size != 4194304:
            raise RuntimeError("no committed image")
        proc = await asyncio.create_subprocess_exec(
            "./esp-emu",
            "--chip",
            "esp32",
            "--firmware",
            str(image),
            "--elf",
            "switch.elf",
            "--wifi-ssid",
            "NeoLab",
            "--wifi-password",
            "NeoLab1234",
            "--timeout",
            "35s",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            stdin=asyncio.subprocess.DEVNULL,
        )
        try:
            await asyncio.wait_for(
                console(proc, asyncio.get_running_loop().create_future()), 45
            )
        finally:
            if proc.returncode is None:
                try:
                    proc.terminate()
                except ProcessLookupError:
                    pass
            await proc.wait()


async def run():
    loop = asyncio.get_running_loop()
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    radio = await open_tcp_server_transport_with_socket(sock)
    link = LocalLink()
    addr = "00:11:22:33:44:55"
    esp = Radio(
        "esp",
        host_source=radio.source,
        host_sink=radio.sink,
        link=link,
        public_address=addr,
    )
    esp.random_address = hci.Address(addr, hci.Address.PUBLIC_DEVICE_ADDRESS)
    ctrl = Controller("central", link=link, public_address="AA:BB:CC:DD:EE:FF")
    host = Host()
    host.controller = ctrl
    ctrl.host = host
    phone = Device(name="Mac bridge", host=host)
    await phone.power_on()
    found, qr = loop.create_future(), loop.create_future()
    phone.on(
        "advertisement", lambda a: not found.done() and found.set_result(a.address)
    )
    await phone.start_scanning()
    smoke = "--smoke" in sys.argv
    state = None if smoke else Flash(ROOT)
    proc = await asyncio.create_subprocess_exec(
        "./esp-emu",
        "--chip",
        "esp32",
        "--firmware",
        *(["switch-merged.bin"] if smoke else [str(state.work), "--save-state"]),
        "--elf",
        "switch.elf",
        "--ble-hci",
        f"tcp:127.0.0.1:{port}",
        "--wifi-ssid",
        "NeoLab",
        "--wifi-password",
        "NeoLab1234",
        "--timeout",
        "1800s",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        stdin=asyncio.subprocess.DEVNULL,
    )
    task = asyncio.create_task(console(proc, qr))
    try:
        code = await asyncio.wait_for(qr, 25)
        if code is None:
            await phone.stop_scanning()
            send(status="Flash restored · Connecting to NeoLab")
            reader = asyncio.StreamReader()
            await loop.connect_read_pipe(
                lambda: asyncio.StreamReaderProtocol(reader), sys.stdin
            )
            await asyncio.wait(
                [asyncio.create_task(reader.read()), asyncio.create_task(proc.wait())],
                return_when=asyncio.FIRST_COMPLETED,
            )
            return
        address = await asyncio.wait_for(found, 15)
        await asyncio.sleep(1)
        await phone.stop_scanning()
        conn = await phone.connect(address, timeout=10)
        peer = Peer(conn)
        await peer.request_mtu(517)
        chars = {}
        labels = {}
        for s in await peer.discover_services():
            if not str(s.uuid).startswith("021A9004-"):
                continue
            service = str(s.uuid)
            for ch in await s.discover_characteristics():
                for desc in await ch.discover_descriptors():
                    if "2901" in str(desc.type):
                        key = str(ch.uuid)
                        chars[key] = ch
                        labels[key] = (await desc.read_value()).decode()
        if "prov-session" not in labels.values():
            raise RuntimeError("no session")
        # Real round trip to the simulated ESP32 before publishing.
        ver = chars[next(k for k, v in labels.items() if v == "proto-ver")]
        await ver.write_value(b"Versions", with_response=True)
        info = json.loads((await ver.read_value()).rstrip(b"\0"))
        send(status="Neo proto-ver OK: " + ", ".join(info.keys()))
        if "--smoke" in sys.argv:
            send(status="Discovered: " + ", ".join(labels.values()))
            return
        send(service=service, chars=labels, qr=code)
        reader = asyncio.StreamReader()
        await loop.connect_read_pipe(
            lambda: asyncio.StreamReaderProtocol(reader), sys.stdin
        )
        async for line in reader:
            req = json.loads(line)
            try:
                ch = chars[req["id"]]
                if "write" in req:
                    await asyncio.wait_for(
                        ch.write_value(
                            base64.b64decode(req["write"]), with_response=True
                        ),
                        15,
                    )
                    send(ok=True)
                else:
                    value = await asyncio.wait_for(ch.read_value(), 15)
                    send(ok=True, data=base64.b64encode(value).decode())
            except Exception as exc:
                send(ok=False, error=type(exc).__name__)
    finally:
        if proc.returncode is None:
            proc.terminate()
        code = await proc.wait()
        if state:
            if not state.commit(code):
                send(status="Flash not saved. Check running.bin")
        task.cancel()


if __name__ == "__main__":
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    try:
        asyncio.run(diagnose() if "--diagnose" in sys.argv else run())
    except BlockingIOError:
        send(status="Flash already in use")
        sys.exit(1)
    except Exception as exc:
        send(status="Bridge stopped: " + type(exc).__name__)
        if os.getenv("BRIDGE_DEBUG"):
            raise
        sys.exit(1)
