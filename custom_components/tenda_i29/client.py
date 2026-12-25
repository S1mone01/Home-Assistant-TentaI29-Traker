import base64
import json
import logging
from datetime import datetime
import requests
import random

_LOGGER = logging.getLogger(__name__)

class TendaI29Client:
    def __init__(self, host: str, password: str) -> None:
        self.host = host
        self.password = password
        self.cookies = None

    def auth(self):
        _LOGGER.debug("Tentativo di autenticazione sul Tenda i29 (%s)", self.host)
        
        password_bytes = self.password.encode('utf-8')
        base64_password = base64.b64encode(password_bytes).decode('utf-8')

        now = datetime.now()
        time_str = f"{now.year};{now.month};{now.day};{now.hour};{now.minute};{now.second}"

        payload = {
            "sysLogin": {
                "username": "admin",
                "password": base64_password,
                "logoff": False,
                "timeZone": 12,
                "time": time_str
            }
        }

        headers = {
            "Content-Type": "application/json",
        }

        rand_param = f"{random.random()}"
        try:
            response = requests.post(
                f"http://{self.host}/goform/modules?{rand_param}",
                headers=headers,
                json=payload,
                verify=False,
                allow_redirects=False,
                timeout=10
            )
            
            if response.cookies:
                self.cookies = response.cookies
                _LOGGER.debug("Autenticazione riuscita, cookie salvati.")
            else:
                _LOGGER.error("Autenticazione fallita: Nessun cookie ricevuto. Status: %s", response.status_code)
        except requests.exceptions.RequestException as err:
            _LOGGER.error("Errore di connessione durante l'autenticazione: %s", err)
            self.cookies = None

    def _api_post(self, payload, expected_key, _retry=True):
        """POST all'API. Se la sessione e' scaduta rifa' il login e riprova una volta."""
        if self.cookies is None:
            self.auth()
        if self.cookies is None:
            return None

        data = None
        try:
            response = requests.post(
                f"http://{self.host}/goform/modules?{random.random()}",
                headers={"Content-Type": "application/json"},
                json=payload,
                cookies=self.cookies,
                allow_redirects=False,
                timeout=10,
            )
            if response.status_code == 200:
                data = response.json()
        except ValueError:
            _LOGGER.debug("Risposta non JSON dal Tenda i29")
        except requests.exceptions.RequestException as err:
            _LOGGER.debug("Errore nella richiesta al Tenda i29: %s", err)

        # A sessione scaduta l'AP puo' rispondere 200 ma senza i dati richiesti
        if isinstance(data, dict) and expected_key in data:
            return data

        self.cookies = None
        if _retry:
            return self._api_post(payload, expected_key, _retry=False)
        return None

    def get_connected_devices(self):
        """Dispositivi connessi (2.4 e 5GHz). None se l'AP non risponde."""
        devices = {}
        ok = False
        for band, query in (
            ("2.4GHz", {}),
            ("5GHz", {"radio": "5G", "ssidIndex": "0"}),
        ):
            data = self._api_post({"wifiClientList": query}, "wifiClientList")
            if data is None:
                _LOGGER.debug("Lista dispositivi %s non disponibile", band)
                continue
            ok = True
            self._parse_device_list(data["wifiClientList"], devices, band)

        return devices if ok else None

    def _parse_device_list(self, client_list, devices, band):
        if not client_list:
            return
        for device in client_list:
            mac = device.get("mac")
            if mac:
                connect_time_sec = int(device.get("connectTime", 0))
                hours = connect_time_sec // 3600
                minutes = (connect_time_sec % 3600) // 60
                
                if hours > 0:
                    connect_time_str = f"{hours}h {minutes}m"
                else:
                    connect_time_str = f"{minutes}m"

                signal_noise = device.get("signNoise", "")
                signal = ""
                if "/" in signal_noise:
                    signal = signal_noise.split("/")[0]

                devices[mac.lower()] = {
                    "ip": device.get("ip", ""),
                    "mac": mac,
                    "connect_time": connect_time_str,
                    "connect_time_sec": connect_time_sec,
                    "tx_rate": device.get("txRate", "0"),
                    "rx_rate": device.get("rxRate", "0"),
                    "signal": signal,
                    "signal_noise": signal_noise,
                    "band": band,
                }
