import http.client
import importlib.util
import json
import re
import tempfile
import threading
import unittest
from copy import deepcopy
from pathlib import Path
from unittest import mock
from urllib.parse import urlencode


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "web" / "pcs-control-panel" / "pcs_control_panel.py"
SPEC = importlib.util.spec_from_file_location("pcs_control_panel", MODULE_PATH)
pcs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pcs)


PUBLIC_DATA = {
    "generated_at": "2026-08-06T12:00:00-04:00",
    "overall": "ok",
    "alerts": [],
    "system": {"status": "ok", "uptime": "2h", "local_time": "noon", "cpu_temperature": "42 C"},
    "network": {"status": "ok", "lan_gateway": "10.42.0.1", "openwrt_online": True, "internet_available": True, "uplink_type": "Wi-Fi", "connected_client_count": 3},
    "remote_management": {"configured": True, "status": "ok", "connection": "connected", "management_address": "10.6.0.7/32", "boot_enabled": True, "firewall_active": True, "latest_handshake": "42s ago", "peer_public_key": "must-not-render"},
    "cellular": {"status": "ok", "modem_present": True, "connected": False, "carrier": "Field Carrier", "signal": "Good", "fallback_policy": "Automatic when Wi-Fi is unavailable", "fallback_active": True, "imei": "must-not-render"},
    "time": {"status": "ok", "chrony_active": True, "synchronized": True, "source": "GNSS"},
    "gnss": {"status": "ok", "receiver_active": True, "fix": "3D fix", "satellites": "8 used", "coordinates": "38.123456, -77.123456", "grid_square": "FM18kc"},
    "storage": {"status": "ok", "usb_mounted": True, "primary_share_available": True, "backup_share_available": True, "usb_free_gb": "40 GB", "backup_free_gb": "8 GB"},
    "services": {"status": "ok", "gpsd_lan_enabled": True},
    "power": {"configured": False},
    "pistar": {"configured": False},
    "aprs": {"configured": False},
    "meshtastic": {"configured": False},
}

ADMIN_DATA = {
    "generated_at": "2026-08-06T12:00:00-04:00",
    "overall": "ok",
    "cards": [{"id": "system", "title": "System", "status": "ok", "summary": "Healthy", "items": []}],
    "client_info": {"router_side_clients": []},
}


class StarlinkPrivacyTests(unittest.TestCase):
    def test_public_card_has_metrics_without_actions_or_pairing(self):
        raw = deepcopy(PUBLIC_DATA)
        raw['starlink'] = {'configured': True, 'available': True, 'status': 'ok', 'state': 'CONNECTED',
            'latency_ms': 0, 'device_id': 'private-device', 'paired_device_id': 'private-pair',
            'allow_reboot': True, 'location': 'private-location'}
        clean = pcs.sanitize_public_dashboard(raw)
        page = pcs.render_public_page(clean).decode()
        self.assertIn('Starlink Telemetry', page)
        self.assertNotIn('private-', page)
        self.assertNotIn('starlink-reboot', page)
        self.assertNotIn('starlink-shutdown', page)
        self.assertNotIn('allow_reboot', str(clean))


class PasswordTests(unittest.TestCase):
    def test_password_record_verifies_without_storing_plaintext(self):
        record = pcs.make_password_record("correct horse battery staple")
        self.assertTrue(pcs.verify_password_record("correct horse battery staple", record))
        self.assertFalse(pcs.verify_password_record("wrong password", record))
        self.assertNotIn("correct horse battery staple", str(record))

    def test_password_minimum_length(self):
        with self.assertRaises(ValueError):
            pcs.make_password_record("too-short")

    def test_password_helper_receives_secrets_only_through_stdin(self):
        completed = mock.Mock(returncode=0, stdout="updated", stderr="")
        with mock.patch.object(pcs.subprocess, "run", return_value=completed) as runner:
            updated, _ = pcs.change_admin_password(
                "correct horse battery staple",
                "new correct horse battery staple",
            )
        self.assertTrue(updated)
        command = runner.call_args.args[0]
        self.assertNotIn("correct horse battery staple", command)
        self.assertNotIn("new correct horse battery staple", command)
        payload = json.loads(runner.call_args.kwargs["input"])
        self.assertEqual(payload["current_password"], "correct horse battery staple")
        self.assertEqual(payload["new_password"], "new correct horse battery staple")


class SessionTests(unittest.TestCase):
    def test_logout_destroys_session(self):
        store = pcs.SessionStore(b"a" * 32, ttl=60)
        cookie, _ = store.create()
        session_id, session = store.validate(cookie)
        self.assertIsNotNone(session)
        store.destroy(session_id)
        self.assertEqual(store.validate(cookie), (None, None))

    def test_tampered_session_is_rejected(self):
        store = pcs.SessionStore(b"a" * 32, ttl=60)
        cookie, _ = store.create()
        self.assertEqual(store.validate(cookie + "x"), (None, None))

    def test_expired_session_is_rejected(self):
        store = pcs.SessionStore(b"a" * 32, ttl=0)
        cookie, _ = store.create()
        self.assertEqual(store.validate(cookie), (None, None))

    def test_password_rotation_destroys_all_sessions(self):
        store = pcs.SessionStore(b"a" * 32, ttl=60)
        first_cookie, _ = store.create()
        second_cookie, _ = store.create()
        store.destroy_all()
        self.assertEqual(store.validate(first_cookie), (None, None))
        self.assertEqual(store.validate(second_cookie), (None, None))


class PublicDataTests(unittest.TestCase):
    def test_wan_usage_is_public_but_nested_identifiers_are_not(self):
        data = deepcopy(PUBLIC_DATA)
        data['network'].update(usage={'rx_bytes': 1, 'tx_bytes': 2, 'total_bytes': 3, 'partial': True, 'interface': 'private-interface'}, uplinks=[{'id': 'starlink', 'name': 'Starlink', 'interface': 'private-interface', 'profile': 'private-profile', 'addresses': ['private-address'], 'usage': {'rx_bytes': 1, 'tx_bytes': 2, 'total_bytes': 3, 'secret': 'private-secret'}}])
        public = pcs.sanitize_public_dashboard(data)
        self.assertNotIn('private-', json.dumps(public))
        self.assertEqual(public['network']['usage']['total_bytes'], 3)
        self.assertEqual(public['network']['uplinks'][0]['usage']['rx_bytes'], 1)

    def test_power_card_is_hidden_until_configured_and_labels_estimate(self):
        hidden = pcs.render_public_page(pcs.sanitize_public_dashboard(PUBLIC_DATA)).decode("utf-8")
        self.assertNotIn("PCS Power", hidden)
        value = deepcopy(PUBLIC_DATA)
        value["power"] = {
            "configured": True, "status": "warn", "input_online": True,
            "input_voltage": 13.8, "input_current": 1.4, "input_power": 19.3,
            "input_charge_since_boot_mah": 245.6, "input_energy_since_boot_wh": 3.39,
            "rail_5v_online": True, "rail_5v_voltage": 5.12,
            "rail_5v_current": 0.8, "rail_5v_power": 4.1,
            "rail_5v_charge_since_boot_mah": 140.2, "rail_5v_energy_since_boot_wh": 0.73,
            "estimated_non_5v_power": 15.2, "low_voltage_active": False,
            "energy_tracking_elapsed_seconds": 630, "shutdown_armed": True,
            "shutdown_remaining_seconds": 72,
            "secret": "must-not-render",
        }
        page = pcs.render_public_page(pcs.sanitize_public_dashboard(value)).decode("utf-8")
        self.assertIn("PCS Power", page)
        self.assertIn("Estimated non-5V load", page)
        self.assertIn("Automatic shutdown", page)
        self.assertIn("72", page)
        self.assertIn("Input energy since boot", page)
        self.assertIn("5V energy since boot", page)
        self.assertNotIn("must-not-render", page)

        collector = (ROOT / "scripts" / "pcs-web-action.sh").read_text(encoding="utf-8")
        self.assertIn('return f"online / {state.upper()}"', collector)
        self.assertIn("power_value(power_input.get('power'), 'W')", collector)

    def test_warning_and_fault_summaries_are_shown_in_both_headers(self):
        public = deepcopy(PUBLIC_DATA)
        public["overall"] = "bad"
        public["alerts"] = [
            {"severity": "warn", "component": "Backup Health", "message": "Automatic backup is overdue", "private": "blocked"},
            {"severity": "bad", "component": "Core Services", "message": "One or more services need attention"},
        ]
        sanitized = pcs.sanitize_public_dashboard(public)
        self.assertNotIn("private", sanitized["alerts"][0])
        public_page = pcs.render_public_page(sanitized).decode("utf-8")
        self.assertIn("Backup Health: Automatic backup is overdue", public_page)
        self.assertIn("Core Services: One or more services need attention", public_page)

        admin = deepcopy(ADMIN_DATA)
        admin["overall"] = "bad"
        admin["alerts"] = public["alerts"]
        admin_page = pcs.render_admin_page(
            admin,
            "csrf-token",
            backup_settings={"version": 2, "enabled": True, "interval_minutes": 12, "keep_history": True},
        ).decode("utf-8")
        self.assertIn("Core Services: One or more services need attention", admin_page)
        self.assertIn("Enable automatic backups", admin_page)
        self.assertIn('value="12"', admin_page)
        self.assertIn('id="backup-settings-dialog"', admin_page)
        self.assertIn("Keep every prior backup snapshot", admin_page)

    def test_backup_settings_helper_uses_fixed_stdin_contract(self):
        completed = mock.Mock(returncode=0, stdout='{"version":2,"enabled":true,"interval_minutes":6,"keep_history":true}', stderr="")
        with mock.patch.object(pcs.subprocess, "run", return_value=completed) as runner:
            updated, _ = pcs.update_backup_settings(True, 6, True)
        self.assertTrue(updated)
        self.assertEqual(
            runner.call_args.args[0],
            ["sudo", "-n", pcs.BACKUP_CONFIG_HELPER, "set-from-stdin"],
        )
        self.assertEqual(json.loads(runner.call_args.kwargs["input"]), {"enabled": True, "interval_minutes": 6, "keep_history": True})

    def test_public_contract_removes_unapproved_fields(self):
        sanitized = pcs.sanitize_public_dashboard(PUBLIC_DATA)
        self.assertNotIn("imei", sanitized["cellular"])
        self.assertEqual(sanitized["cellular"]["fallback_policy"], "Automatic when Wi-Fi is unavailable")
        self.assertTrue(sanitized["cellular"]["fallback_active"])
        self.assertEqual(sanitized["gnss"]["coordinates"], "38.123456, -77.123456")
        self.assertEqual(sanitized["gnss"]["grid_square"], "FM18kc")
        self.assertNotIn("peer_public_key", sanitized["remote_management"])

    def test_remote_management_card_is_privacy_safe_on_public_and_detailed_on_admin(self):
        sanitized = pcs.sanitize_public_dashboard(PUBLIC_DATA)
        public_page = pcs.render_public_page(sanitized).decode("utf-8")
        self.assertIn("Remote Management", public_page)
        self.assertIn("10.6.0.7/32", public_page)
        self.assertIn("42s ago", public_page)
        self.assertNotIn("must-not-render", public_page)

        admin = deepcopy(ADMIN_DATA)
        admin["cards"].append({
            "id": "remote-management",
            "title": "Remote Management",
            "status": "ok",
            "summary": "WireGuard remote management connected",
            "items": [{"label": "Approved routes", "value": "10.6.0.1/32, 10.6.0.2/32"}],
        })
        admin_page = pcs.render_admin_details_page(admin, "csrf-token").decode("utf-8")
        self.assertIn("WireGuard remote management connected", admin_page)
        self.assertIn("Approved routes", admin_page)

        collector = (ROOT / "scripts" / "pcs-web-action.sh").read_text(encoding="utf-8")
        self.assertIn('"id": "remote-management"', collector)
        self.assertIn('"latest_handshake": wireguard_handshake_label', collector)

    def test_offline_mode_is_warning_card_but_healthy_overall_header(self):
        offline = deepcopy(PUBLIC_DATA)
        offline["offline"] = True
        offline["overall"] = "ok"
        offline["network"].update({
            "status": "warn",
            "offline": True,
            "internet_available": False,
            "uplink_type": "Offline",
        })
        sanitized = pcs.sanitize_public_dashboard(offline)
        page = pcs.render_public_page(sanitized).decode("utf-8")
        self.assertTrue(sanitized["offline"])
        self.assertEqual(sanitized["overall"], "ok")
        self.assertEqual(sanitized["network"]["status"], "warn")
        self.assertIn('<span class="badge ok">OK - Offline</span>', page)
        self.assertIn('<span class="badge warn">WARN</span>', page)

    def test_openwrt_router_offline_is_a_hard_fault(self):
        router_offline = deepcopy(PUBLIC_DATA)
        router_offline["overall"] = "bad"
        router_offline["network"].update({
            "status": "bad",
            "openwrt_online": False,
        })
        sanitized = pcs.sanitize_public_dashboard(router_offline)
        page = pcs.render_public_page(sanitized).decode("utf-8")
        self.assertEqual(sanitized["overall"], "bad")
        self.assertEqual(sanitized["network"]["status"], "bad")
        self.assertIn('<span class="badge bad">BAD</span>', page)
        self.assertIn("OpenWrt AP online", page)
        self.assertIn(">No<", page)

        collector = (ROOT / "scripts" / "pcs-web-action.sh").read_text(encoding="utf-8")
        self.assertIn("router_offline = not openwrt_online", collector)
        self.assertIn("if not network_core_ok or router_offline", collector)
        self.assertIn("OpenWrt AP / switch offline at 10.42.0.2", collector)

    def test_admin_header_uses_offline_suffix_without_bad_status(self):
        offline = deepcopy(ADMIN_DATA)
        offline["offline"] = True
        page = pcs.render_admin_page(offline, "csrf-token").decode("utf-8")
        self.assertIn('<span class="badge ok">OK - Offline</span>', page)

    def test_aprs_card_is_hidden_until_hardware_profile_is_active(self):
        staged = deepcopy(PUBLIC_DATA)
        staged["aprs"] = {
            "configured": False,
            "status": "ok",
            "service": "staged / disabled",
            "radio": "waiting for hardware",
            "frequency": "not selected",
            "tx_state": "disabled during staging",
        }
        self.assertNotIn("APRS / Packet", pcs.render_public_page(staged).decode("utf-8"))

        active = deepcopy(PUBLIC_DATA)
        active["aprs"] = {
            "configured": True,
            "status": "ok",
            "service": "active",
            "radio": "USB audio / receive-only",
            "callsign": "W8IJC-10",
            "role": "digi-IGate / GPS tracker",
            "frequency": "144.550 MHz",
            "modem": "1200 baud AFSK",
            "aprs_is_profile": "two-way via noam.aprs2.net; all eligible RF to APRS-IS",
            "digipeater": "WIDE1-1 only (fill-in)",
            "beacon": "GPS every 10 minutes",
            "kiss": "AGW 10.42.0.1:8000 / KISS 10.42.0.1:8001",
            "fx25": "disabled",
            "packets": "3 last hour / 12 last 24h",
            "last_heard": "2026-08-17T20:15:00Z",
            "tx_state": "enabled",
            "aprs_is_passcode": "must-not-render",
            "ptt_gpio": "must-not-render",
            "audio_device": "must-not-render",
        }
        sanitized = pcs.sanitize_public_dashboard(active)
        page = pcs.render_public_page(sanitized).decode("utf-8")
        self.assertNotIn("radio", sanitized["aprs"])
        self.assertNotIn("aprs_is_passcode", sanitized["aprs"])
        self.assertNotIn("ptt_gpio", sanitized["aprs"])
        self.assertNotIn("audio_device", sanitized["aprs"])
        self.assertIn("APRS / Packet", page)
        self.assertIn("W8IJC-10", page)
        self.assertIn("144.550 MHz", page)
        self.assertIn("two-way via noam.aprs2.net; all eligible RF to APRS-IS", page)
        self.assertIn("WIDE1-1 only (fill-in)", page)
        self.assertIn("AGW 10.42.0.1:8000 / KISS 10.42.0.1:8001", page)
        self.assertIn("3 last hour / 12 last 24h", page)
        self.assertIn("2026-08-17T20:15:00Z", page)
        self.assertNotIn("USB audio", page)
        self.assertNotIn("must-not-render", page)

    def test_aprs_mailbox_is_aggregate_only_public_and_detailed_for_admin(self):
        public = deepcopy(PUBLIC_DATA)
        public["aprs"] = {
            "configured": True,
            "status": "ok",
            "callsign": "W8IJC-10",
            "agent_enabled": True,
            "agent_status": "ok",
            "agent_connection": "connected",
            "agent_packets_received": 14,
            "agent_messages_received": 4,
            "mailbox_messages": 2,
            "mailbox_unread": 1,
            "last_mailbox_message": "30 seconds ago",
            "mailbox_sender": "W8IJC-7",
            "mailbox_body": "private field note",
        }
        sanitized = pcs.sanitize_public_dashboard(public)
        page = pcs.render_public_page(sanitized).decode("utf-8")
        self.assertEqual(sanitized["aprs"]["mailbox_unread"], 1)
        self.assertIn("APRS Mailbox", page)
        self.assertIn("Unread messages", page)
        self.assertIn("30 seconds ago", page)
        self.assertNotIn("W8IJC-7", page)
        self.assertNotIn("private field note", page)

        admin = deepcopy(ADMIN_DATA)
        admin["cards"].append({
            "id": "aprs-mailbox",
            "title": "APRS Mailbox",
            "status": "warn",
            "summary": "1 unread / 2 stored",
            "items": [{"label": "W8IJC-7 · 42", "value": "private field note"}],
        })
        admin_page = pcs.render_admin_details_page(admin, "csrf-token").decode("utf-8")
        self.assertIn("APRS Mailbox", admin_page)
        self.assertIn("W8IJC-7", admin_page)
        self.assertIn("private field note", admin_page)

    def test_aprs_mailbox_read_action_is_fixed_confirmed_and_installed(self):
        self.assertIn("aprs-mailbox-read", pcs.ACTION_MAP)
        self.assertIn("aprs-mailbox-read", pcs.ACTION_CONFIRMS)
        self.assertIn("aprs-mailbox-read", pcs.DANGEROUS_ACTIONS)
        dispatcher = (ROOT / "scripts" / "pcs-web-action.sh").read_text(encoding="utf-8")
        installer = (ROOT / "scripts" / "setup-pcs-control-panel.sh").read_text(encoding="utf-8")
        self.assertIn("aprs-mailbox-read)", dispatcher)
        self.assertIn("--mark-mailbox-read", dispatcher)
        self.assertIn("${DISPATCHER_DST} aprs-mailbox-read", installer)

    def test_graywolf_access_cards_are_shown_on_public_and_admin_pages(self):
        active = deepcopy(PUBLIC_DATA)
        active["aprs"] = {
            "configured": True,
            "status": "ok",
            "service": "active",
            "engine": "graywolf",
            "callsign": "W8IJC-10",
            "graywolf_url": "http://10.42.0.1:8070/",
            "graywolf_gain": "-15.5 dB",
            "graywolf_tx_timing": "500 ms delay / 50 ms tail",
            "graywolf_igate": "disabled; both directions off",
            "graywolf_beacon_path": "RF only",
        }
        public_page = pcs.render_public_page(
            pcs.sanitize_public_dashboard(active)
        ).decode("utf-8")
        self.assertIn("Graywolf APRS", public_page)
        self.assertIn("Open Graywolf dashboard", public_page)
        self.assertIn('href="http://10.42.0.1:8070/"', public_page)
        self.assertIn("-15.5 dB", public_page)
        self.assertIn("disabled; both directions off", public_page)
        self.assertIn("RF only", public_page)

        admin = deepcopy(ADMIN_DATA)
        admin["aprs"] = active["aprs"]
        admin_page = pcs.render_admin_details_page(admin, "csrf-token").decode("utf-8")
        self.assertIn("Graywolf operator configuration and diagnostics", admin_page)
        self.assertIn("Open Graywolf dashboard", admin_page)
        self.assertIn("500 ms delay / 50 ms tail", admin_page)

        collector = (ROOT / "scripts" / "pcs-web-action.sh").read_text(encoding="utf-8")
        self.assertIn("def graywolf_runtime", collector)
        self.assertIn('"gate_rf_to_is": bool(igate[2])', collector)
        self.assertIn('graywolf_url = "http://10.42.0.1:8070/"', collector)

    def test_meshtastic_card_is_privacy_safe_and_hidden_until_active(self):
        staged = deepcopy(PUBLIC_DATA)
        staged["meshtastic"] = {
            "configured": False,
            "status": "ok",
            "service": "staged / disabled",
        }
        self.assertNotIn("Meshtastic / MQTT", pcs.render_public_page(staged).decode("utf-8"))

        active = deepcopy(PUBLIC_DATA)
        active["meshtastic"] = {
            "configured": True,
            "status": "ok",
            "service": "active",
            "node": "W8IJC PCS Portable Node (IJC1)",
            "hardware": "RAK4631",
            "firmware": "2.7.26.54e0d8d",
            "transport": "usb-serial",
            "radio_link": "connected",
            "mqtt": "connected",
            "broker": "mqtt.neomesh.org:1883 (plaintext)",
            "mqtt_policy": "enabled / client proxy / broker matched",
            "rf_igate": "ready; public LongFast RF uplink with sender consent",
            "map_reporting": "enabled; location opted in; every 60m; precision 15",
            "downlink_filters": 2,
            "mqtt_activity": "4 up / 2 down",
            "map_mqtt": "connected; 4 mirrored uplinks",
            "mesh_activity": "12 RX / 7 TX",
            "remote_nodes": "2 recent / 3 observed",
            "last_heard": "2026-08-24T03:30:00+00:00",
            "gpsd_position": "GPSD active; 4 sent; last 2m ago",
            "case_environment": "83.2 F / 60.5% RH",
            "utilization": "channel 1.5% / TX 0.1%",
            "power": "external; 4.242 V",
            "mqtt_password": "must-not-render",
            "subscription_topics": "must-not-render",
            "remote_identities": "must-not-render",
            "position_coordinates": "must-not-render",
        }
        sanitized = pcs.sanitize_public_dashboard(active)
        page = pcs.render_public_page(sanitized).decode("utf-8")
        self.assertIn("Meshtastic / MQTT", page)
        self.assertIn("W8IJC PCS Portable Node (IJC1)", page)
        self.assertIn("mqtt.neomesh.org:1883 (plaintext)", page)
        self.assertIn("enabled / client proxy / broker matched", page)
        self.assertIn("ready; public LongFast RF uplink with sender consent", page)
        self.assertIn("enabled; location opted in; every 60m; precision 15", page)
        self.assertIn("connected; 4 mirrored uplinks", page)
        self.assertIn("GPSD active; 4 sent; last 2m ago", page)
        self.assertNotIn("mqtt_password", sanitized["meshtastic"])
        self.assertNotIn("subscription_topics", sanitized["meshtastic"])
        self.assertNotIn("remote_identities", sanitized["meshtastic"])
        self.assertNotIn("position_coordinates", sanitized["meshtastic"])
        self.assertNotIn("must-not-render", page)

    def test_meshtastic_admin_actions_are_fixed_and_confirm_restart(self):
        self.assertIn("meshtastic-status", pcs.ACTION_MAP)
        self.assertIn("restart-meshtastic", pcs.ACTION_MAP)
        self.assertIn("restart-meshtastic", pcs.DANGEROUS_ACTIONS)
        self.assertIn("restart-meshtastic", pcs.ACTION_CONFIRMS)
        dispatcher = (ROOT / "scripts" / "pcs-web-action.sh").read_text(encoding="utf-8")
        installer = (ROOT / "scripts" / "setup-pcs-control-panel.sh").read_text(encoding="utf-8")
        self.assertIn("MESHTASTIC_STATUS_FILE", dispatcher)
        self.assertIn("meshtastic_status_action()", dispatcher)
        self.assertIn("restart_meshtastic_action()", dispatcher)
        self.assertIn("meshtastic_radio_policy_ok", dispatcher)
        self.assertIn("Public map report", dispatcher)
        self.assertIn("meshtastic-status)", dispatcher)
        self.assertIn("restart-meshtastic)", dispatcher)
        self.assertIn("${DISPATCHER_DST} meshtastic-status", installer)
        self.assertIn("${DISPATCHER_DST} restart-meshtastic", installer)


class RouteSecurityTests(unittest.TestCase):
    def test_gnss_login_head_post_csrf_and_redacted_export(self):
        for method in ('GET', 'HEAD', 'POST'):
            status, _, _ = self.request(method, '/admin/gnss', 'operation=stop-spectrum' if method == 'POST' else None,
                                        {'Content-Type': 'application/x-www-form-urlencoded'} if method == 'POST' else None)
            self.assertEqual(status, 303)
        cookie = self.login()
        fixture = {'state': 'Fresh', 'messages': {}, 'assistance': {'live_state': 'Disabled'}}
        with mock.patch.object(pcs, 'gnss_request', return_value=fixture) as helper:
            headers = {'Cookie': cookie, 'Content-Type': 'application/x-www-form-urlencoded'}
            status, _, page = self.request('GET', '/admin/gnss', headers=headers)
            self.assertEqual(status, 200)
            self.assertIn('GNSS Information', page)
            self.assertNotIn('Start Spectrum Capture', page)
            status, _, page = self.request('GET', '/admin/gnss?section=rf', headers=headers)
            self.assertEqual(status, 200)
            self.assertIn('Start Spectrum Capture', page)
            self.assertIn('disabled>Start Spectrum Capture', page)
            csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
            for path in ('/admin/gnss', '/admin/gnss/export'):
                self.assertEqual(self.request('POST', path, urlencode({'operation': 'refresh-predictive'}), headers)[0], 403)
            status, response_headers, content = self.request('POST', '/admin/gnss/export', urlencode({'csrf': csrf}), headers)
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(content), fixture)
            self.assertIn('no-store', response_headers.get('Cache-Control'))
            status, response_headers, _ = self.request('POST', '/admin/gnss', urlencode({'csrf': csrf, 'operation': 'stop-spectrum'}), headers)
            self.assertEqual(status, 303)
            self.assertEqual(response_headers['Location'], '/admin/gnss?section=rf&saved=1')
            helper.assert_called_with({'operation': 'stop-spectrum'})

    def test_gnss_unavailable_and_untrusted_query_are_escaped(self):
        cookie = self.login()
        with mock.patch.object(pcs, 'gnss_request', side_effect=ValueError('private-secret-query')):
            status, _, page = self.request('GET', '/admin/gnss?view=%3Cscript%3E&trace=%3Cscript%3E', headers={'Cookie': cookie})
            self.assertEqual(status, 200)
            self.assertNotIn('private-secret-query', page)
            self.assertNotIn('<script>', page)
            self.assertIn('unavailable', page)

    def test_gnss_helper_fixed_argv_and_stdin_only(self):
        with mock.patch.object(pcs.subprocess, 'run', return_value=mock.Mock(returncode=0, stdout='{}')) as runner:
            pcs.gnss_request({'operation': 'policy', 'window_days': '7'})
            self.assertEqual(runner.call_args.args[0], ['sudo', '-n', '/usr/local/sbin/pcs-gnss-info', 'web-update'])
            self.assertIn('window_days', runner.call_args.kwargs['input'])
            self.assertNotIn('shell', runner.call_args.kwargs)

    def test_gnss_plot_uses_measured_points_and_keeps_gaps(self):
        plot = pcs.gnss_plot([('L1', [(100, 0), (110, 42)])], 'Hz', 'dB', 'Measured')
        self.assertEqual(plot.count('<circle '), 2)
        self.assertNotIn('<polyline', plot)
        self.assertIn('100, 0', plot)
        self.assertIn('110, 42', plot)

    def test_gnss_export_schema_discards_credentials_coordinates_and_altitude(self):
        value = {'chipcode': 'private-credential', 'receiver': {'model': 'NEO-F10N', 'binding': 'private-chip'},
                 'messages': {'navigation': {'state': 'Fresh', 'data': {'latitude': 'private-position', 'altitude_msl_m': 'private-altitude', 'horizontal_accuracy_m': 2}},
                              'satellites': {'data': {'rows': [{'svid': 1, 'elevation_deg': 'private-elevation', 'azimuth_deg': 'private-azimuth'}]}}},
                 'assistance': {'credentials': 'Configured', 'chipcode': 'private-token', 'usage': {'downloaded_bytes': 100}}}
        exported = pcs.gnss_redacted(value)
        self.assertNotIn('private-', json.dumps(exported))
        self.assertEqual(exported['messages']['navigation']['data'], {'horizontal_accuracy_m': 2})
        self.assertEqual(exported['assistance']['usage']['downloaded_bytes'], 100)

    def test_bandwidth_requires_login_csrf_and_fixed_helper(self):
        with mock.patch.object(pcs, 'bandwidth_request', return_value={'config': {}}) as helper:
            status, _, _ = self.request('GET', '/admin/bandwidth')
            self.assertEqual(status, 303)
            helper.assert_not_called()
            cookie = self.login()
            status, _, page = self.request('GET', '/admin/', headers={'Cookie': cookie})
            csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
            form = {'csrf': 'wrong', 'operation': 'client', 'ip': '10.42.0.2', 'revision': 'x'}
            status, _, _ = self.request('POST', '/admin/bandwidth', urlencode(form), {'Cookie': cookie})
            self.assertEqual(status, 403)
            helper.assert_not_called()
            form['csrf'] = csrf
            status, _, _ = self.request('POST', '/admin/bandwidth', urlencode(form), {'Cookie': cookie})
            self.assertEqual(status, 303)
            helper.assert_called_once_with({'operation': 'client', 'ip': '10.42.0.2', 'revision': 'x', 'unlimited': False})

    def test_bandwidth_values_are_html_escaped(self):
        body = pcs.render_bandwidth_page({'config': {'profiles': {}, 'clients': [{'ip': '10.42.0.2', 'name': '<script>evil</script>'}]}}, 'token').decode()
        self.assertNotIn('<script>evil', body)
        self.assertIn('&lt;script&gt;', body)

    def test_power_settings_requires_session_csrf_and_valid_capacity(self):
        form = {"dc_source": "power_supply", "battery_capacity_wh": "500"}
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        with mock.patch.object(pcs.subprocess, "run") as run:
            status, _, _ = self.request("POST", "/admin/power-settings", urlencode(form), headers)
            self.assertEqual(status, 303)
            run.assert_not_called()
        cookie = self.login()
        headers["Cookie"] = cookie
        _, _, page = self.request("GET", "/admin/", headers={"Cookie": cookie})
        csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
        with mock.patch.object(pcs.subprocess, "run", return_value=mock.Mock(returncode=0)) as run:
            status, _, _ = self.request("POST", "/admin/power-settings", urlencode(form), headers)
            self.assertEqual(status, 403)
            run.assert_not_called()
            form["csrf"] = csrf
            form["battery_capacity_wh"] = "nan"
            status, _, _ = self.request("POST", "/admin/power-settings", urlencode(form), headers)
            self.assertEqual(status, 400)
            run.assert_not_called()
            form["battery_capacity_wh"] = "500"
            status, _, _ = self.request("POST", "/admin/power-settings", urlencode(form), headers)
            self.assertEqual(status, 303)
            self.assertEqual(json.loads(run.call_args.kwargs["input"]), {"dc_source": "power_supply", "battery_capacity_wh": 500})
            self.assertEqual(run.call_args.args[0], ["sudo", "-n", "/usr/local/sbin/pcs-power-monitor", "set-session"])

    def test_cooling_requires_authentication_csrf_and_fixed_helper(self):
        with mock.patch.object(pcs, 'cooling_request', return_value={}) as helper:
            for method in ('GET', 'HEAD', 'POST'):
                status, _, _ = self.request(method, '/admin/cooling',
                    urlencode({'operation':'mode','mode':'outdoor'}) if method == 'POST' else None,
                    {'Content-Type':'application/x-www-form-urlencoded'})
                self.assertEqual(status,303)
            helper.assert_not_called()
            cookie = self.login()
            headers = {'Cookie':cookie,'Content-Type':'application/x-www-form-urlencoded'}
            status, _, page = self.request('GET','/admin/cooling',headers=headers)
            self.assertEqual(status,200)
            csrf = re.search(r'name="csrf" value="([^"]+)"',page).group(1)
            helper.reset_mock()
            status, _, _ = self.request('POST','/admin/cooling',urlencode({'operation':'mode','mode':'outdoor','csrf':'bad'}),headers)
            self.assertEqual(status,403)
            helper.assert_not_called()
            status, _, _ = self.request('POST','/admin/cooling',urlencode({'operation':'mode','mode':'outdoor','csrf':csrf}),headers)
            self.assertEqual(status,303)
            helper.assert_called_once_with({'operation':'mode','mode':'outdoor'})

    def test_cooling_page_escapes_names_and_offers_all_profiles(self):
        page = pcs.render_cooling_page({'config':{'sensors':[]},'status':{'warnings':['<script>fault</script>']}},'csrf').decode()
        self.assertIn('&lt;script&gt;fault&lt;/script&gt;',page)
        self.assertIn('<option value="silent">Silent</option>', page)
        self.assertIn('<option value="standard" selected>Standard</option>', page)
        self.assertIn('<option value="outdoor">Outdoor (Aggressive)</option>', page)
        self.assertIn('<option value="full">Full</option>', page)
        self.assertIn('value="stop-test"',page)
        self.assertIn('value="manual"',page)
        self.assertIn('Restore maximum cooling now',page)
        self.assertIn('method="POST"',page)

    def test_public_temperatures_are_read_only_and_hide_probe_ids(self):
        data = deepcopy(PUBLIC_DATA)
        data['cooling'] = {
            'profile': 'Standard', 'ambient_c': 0, 'brick_c': 43.25, 'modem_c': None,
            'cpu_c': {'rom': '28-000000dbd04a'}, 'rom': '28-000000dbd04a',
        }
        with (
            mock.patch.object(pcs, 'get_public_dashboard', return_value=pcs.sanitize_public_dashboard(data)),
            mock.patch.object(pcs, 'cooling_request') as private_helper,
        ):
            status, _, page = self.request('GET', '/status/')
            self.assertEqual(status, 200)
            card = page.split('id="cooling"', 1)[1].split('</article>', 1)[0]
            self.assertIn('Router/Brick heatsink', card)
            self.assertIn('32.0°F / 0.0°C', card)
            self.assertIn('Unavailable', card)
            self.assertNotIn('<form', card)
            self.assertNotIn('28-000000dbd04a', page)
            status, _, body = self.request('GET', '/api/public-status')
            self.assertEqual(status, 200)
            cooling = json.loads(body)['cooling']
            self.assertEqual(cooling['ambient_c'], 0)
            self.assertIsNone(cooling['cpu_c'])
            self.assertNotIn('rom', cooling)
            private_helper.assert_not_called()

    def test_detailed_diagnostics_are_separate_and_authenticated(self):
        status, headers, _ = self.request("GET", "/admin/details")
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/admin/login")
        cookie = self.login()
        data = deepcopy(ADMIN_DATA)
        data['cards'].append({'id': 'future', 'title': 'Private diagnostic sentinel',
                              'items': [{'label': 'Private field', 'value': '<script>private-marker</script>'}]})
        data['client_info'] = {'router_side_clients': [{'name': 'private-client-marker', 'ip': '10.42.0.123'}]}
        with mock.patch.object(pcs, 'get_admin_dashboard', return_value=data):
            status, _, clean = self.request('GET', '/admin/', headers={'Cookie': cookie})
            self.assertEqual(status, 200)
            self.assertNotIn('Private diagnostic sentinel', clean)
            self.assertNotIn('private-client-marker', clean)
            status, _, detail = self.request('GET', '/admin/details', headers={'Cookie': cookie})
            self.assertEqual(status, 200)
            self.assertIn('Private diagnostic sentinel', detail)
            self.assertIn('private-client-marker', detail)
            self.assertIn('&lt;script&gt;private-marker&lt;/script&gt;', detail)

    @classmethod
    def setUpClass(cls):
        cls.tempdir = tempfile.TemporaryDirectory()
        credential = str(Path(cls.tempdir.name) / "admin.json")
        pcs.write_password_record(credential, "correct horse battery staple")
        pcs.AUTH = pcs.AuthManager(credential)
        pcs.SESSIONS = pcs.SessionStore(b"b" * 32, ttl=120)
        pcs.LOGIN_LIMITER = pcs.LoginLimiter()
        cls.action_mock = mock.Mock(return_value=(0, "action complete"))
        cls.password_change_mock = mock.Mock(return_value=(True, "Password updated."))
        cls.patchers = [
            mock.patch.object(pcs, "get_public_dashboard", return_value=pcs.sanitize_public_dashboard(PUBLIC_DATA)),
            mock.patch.object(pcs, "get_admin_dashboard", return_value=ADMIN_DATA),
            mock.patch.object(pcs, "run_action", cls.action_mock),
            mock.patch.object(pcs, "change_admin_password", cls.password_change_mock),
        ]
        for patcher in cls.patchers:
            patcher.start()
        cls.server = pcs.ReusableThreadingHTTPServer(("127.0.0.1", 0), pcs.Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.port = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        for patcher in reversed(cls.patchers):
            patcher.stop()
        cls.tempdir.cleanup()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        content = response.read().decode("utf-8")
        response_headers = response.headers
        connection.close()
        return response.status, response_headers, content

    def login(self):
        status, headers, page = self.request("GET", "/admin/login")
        self.assertEqual(status, 200)
        csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
        login_cookie = headers.get("Set-Cookie").split(";", 1)[0]
        body = urlencode({"csrf": csrf, "password": "correct horse battery staple"})
        status, headers, _ = self.request(
            "POST",
            "/admin/login",
            body,
            {"Content-Type": "application/x-www-form-urlencoded", "Cookie": login_cookie},
        )
        self.assertEqual(status, 303)
        session_cookie = next(
            value.split(";", 1)[0]
            for value in headers.get_all("Set-Cookie")
            if value.startswith("pcs_admin_session=")
        )
        return session_cookie

    def test_location_settings_require_session_csrf_confirmation_and_finite_values(self):
        fixture = {'config': {'enabled': True, 'latitude': 0, 'longitude': 0}, 'status': {'source': 'Manual'}}
        with mock.patch.object(pcs, 'location_request', return_value=fixture) as helper:
            for method in ['GET', 'POST']:
                self.assertEqual(self.request(method, '/admin/location', 'csrf=invalid' if method == 'POST' else None,
                                              {'Content-Type': 'application/x-www-form-urlencoded'})[0], 303)
            helper.assert_not_called()
            cookie = self.login()
            status, _, page = self.request('GET', '/admin/location', headers={'Cookie': cookie})
            self.assertEqual(status, 200)
            self.assertIn('Manual', page)
            csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
            headers = {'Cookie': cookie, 'Content-Type': 'application/x-www-form-urlencoded'}
            helper.reset_mock()
            self.assertEqual(self.request('POST', '/admin/location', urlencode({'csrf': 'bad'}), headers)[0], 403)
            helper.assert_not_called()
            payload = {'csrf': csrf, 'enabled': 'yes', 'latitude': '0', 'longitude': '0', 'confirm': 'yes'}
            for invalid in [{'confirm': ''}, {'latitude': 'nan'}, {'longitude': 'inf'}, {'latitude': '91'}, {'longitude': ''}]:
                self.assertEqual(self.request('POST', '/admin/location', urlencode(dict(payload, **invalid)), headers)[0], 400)
            helper.assert_not_called()
            status, response_headers, _ = self.request('POST', '/admin/location', urlencode(dict(payload, persist='yes')), headers)
            self.assertEqual(status, 303)
            self.assertEqual(response_headers['Location'], '/admin/location?saved=1')
            self.assertEqual(helper.call_args.args[0], {'version': 1, 'enabled': True, 'persist': True, 'latitude': 0.0, 'longitude': 0.0, 'altitude_m': None})

    def test_public_home_keeps_admin_footer_and_public_api_allows_coordinates(self):
        status, _, page = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertEqual(page[page.index("<footer"):].count("Admin Login"), 1)
        self.assertNotIn("Open Cockpit", page)
        self.assertNotIn("must-not-render", page)

        status, _, public_json = self.request("GET", "/api/public-status")
        self.assertEqual(status, 200)
        self.assertNotIn("imei", public_json.lower())
        self.assertIn("38.123456, -77.123456", public_json)
        self.assertIn("FM18kc", public_json)

    def test_unauthenticated_admin_get_redirects_to_login(self):
        status, headers, _ = self.request("GET", "/admin/")
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/admin/login")

    def test_unauthenticated_direct_action_post_is_rejected(self):
        self.action_mock.reset_mock()
        body = urlencode({"csrf": "invalid", "action": "status"})
        status, headers, _ = self.request("POST", "/admin/run", body, {"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/admin/login")
        self.action_mock.assert_not_called()

    def test_unauthenticated_password_change_is_rejected(self):
        self.password_change_mock.reset_mock()
        body = urlencode({
            "csrf": "invalid",
            "current_password": "correct horse battery staple",
            "new_password": "new correct horse battery staple",
            "confirm_password": "new correct horse battery staple",
        })
        status, headers, _ = self.request("POST", "/admin/password", body, {"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/admin/login")
        self.password_change_mock.assert_not_called()

    def test_incorrect_password_is_rejected(self):
        status, headers, page = self.request("GET", "/admin/login")
        self.assertEqual(status, 200)
        csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
        login_cookie = headers.get("Set-Cookie").split(";", 1)[0]
        body = urlencode({"csrf": csrf, "password": "definitely the wrong password"})
        status, _, page = self.request(
            "POST",
            "/admin/login",
            body,
            {"Content-Type": "application/x-www-form-urlencoded", "Cookie": login_cookie},
        )
        self.assertEqual(status, 401)
        self.assertIn("Incorrect administrator password", page)

    def test_oversized_login_password_is_rejected(self):
        status, headers, page = self.request("GET", "/admin/login")
        self.assertEqual(status, 200)
        csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
        login_cookie = headers.get("Set-Cookie").split(";", 1)[0]
        body = urlencode({"csrf": csrf, "password": "x" * (pcs.MAX_PASSWORD_LENGTH + 1)})
        status, _, page = self.request(
            "POST",
            "/admin/login",
            body,
            {"Content-Type": "application/x-www-form-urlencoded", "Cookie": login_cookie},
        )
        self.assertEqual(status, 401)
        self.assertIn("Incorrect administrator password", page)

    def test_login_csrf_action_and_logout_flow(self):
        session_cookie = self.login()
        status, _, admin_page = self.request("GET", "/admin/", headers={"Cookie": session_cookie})
        self.assertEqual(status, 200)
        self.assertIn('<main class="admin-main" id="workspace-main">', admin_page)
        self.assertIn('aria-label="Administration sections"', admin_page)
        self.assertIn("Change Admin Password", admin_page)
        self.assertIn("Forgotten passwords require the PCS terminal", admin_page)
        csrf = re.search(r'name="csrf" value="([^"]+)"', admin_page).group(1)

        self.action_mock.reset_mock()
        bad_body = urlencode({"csrf": "wrong", "action": "status"})
        status, _, _ = self.request("POST", "/admin/run", bad_body, {"Content-Type": "application/x-www-form-urlencoded", "Cookie": session_cookie})
        self.assertEqual(status, 403)
        self.action_mock.assert_not_called()

        good_body = urlencode({"csrf": csrf, "action": "status"})
        status, _, page = self.request("POST", "/admin/run", good_body, {"Content-Type": "application/x-www-form-urlencoded", "Cookie": session_cookie})
        self.assertEqual(status, 200)
        self.assertIn("action complete", page)
        self.action_mock.assert_called_once_with("status")

        logout_body = urlencode({"csrf": csrf})
        status, _, _ = self.request("POST", "/admin/logout", logout_body, {"Content-Type": "application/x-www-form-urlencoded", "Cookie": session_cookie})
        self.assertEqual(status, 303)
        status, headers, _ = self.request("GET", "/admin/", headers={"Cookie": session_cookie})
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/admin/login")

    def test_authenticated_password_change_flow(self):
        session_cookie = self.login()
        status, _, page = self.request("GET", "/admin/password", headers={"Cookie": session_cookie})
        self.assertEqual(status, 200)
        self.assertIn("Forgotten passwords cannot be changed here", page)
        self.assertIn("--reset-admin-password", page)
        csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)

        self.password_change_mock.reset_mock()
        mismatch = urlencode({
            "csrf": csrf,
            "current_password": "correct horse battery staple",
            "new_password": "new correct horse battery staple",
            "confirm_password": "different correct horse battery staple",
        })
        status, _, page = self.request("POST", "/admin/password", mismatch, {"Content-Type": "application/x-www-form-urlencoded", "Cookie": session_cookie})
        self.assertEqual(status, 400)
        self.assertIn("did not match", page)
        self.password_change_mock.assert_not_called()

        wrong_current = urlencode({
            "csrf": csrf,
            "current_password": "incorrect current password",
            "new_password": "new correct horse battery staple",
            "confirm_password": "new correct horse battery staple",
        })
        status, _, page = self.request("POST", "/admin/password", wrong_current, {"Content-Type": "application/x-www-form-urlencoded", "Cookie": session_cookie})
        self.assertEqual(status, 401)
        self.assertIn("Current administrator password was incorrect", page)
        self.password_change_mock.assert_not_called()

        valid = urlencode({
            "csrf": csrf,
            "current_password": "correct horse battery staple",
            "new_password": "new correct horse battery staple",
            "confirm_password": "new correct horse battery staple",
        })
        status, headers, _ = self.request("POST", "/admin/password", valid, {"Content-Type": "application/x-www-form-urlencoded", "Cookie": session_cookie})
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/admin/login?changed=1")
        self.password_change_mock.assert_called_once_with(
            "correct horse battery staple",
            "new correct horse battery staple",
        )
        status, headers, _ = self.request("GET", "/admin/", headers={"Cookie": session_cookie})
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/admin/login")


if __name__ == "__main__":
    unittest.main()
