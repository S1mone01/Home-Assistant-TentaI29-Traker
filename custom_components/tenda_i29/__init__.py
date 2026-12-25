from datetime import timedelta
import logging
from time import monotonic
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.const import Platform, CONF_HOST, CONF_PASSWORD
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN
from .client import TendaI29Client

PLATFORMS = [Platform.DEVICE_TRACKER, Platform.SENSOR]

_LOGGER = logging.getLogger(__name__)

CONSIDER_HOME = 180  # secondi prima di segnare un dispositivo come disconnesso
MAX_FAILURES = 3     # letture fallite di fila prima di "non disponibile"

async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Configura l'integrazione Tenda i29."""
    return True

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Configura il Tenda i29 da un Config Entry."""
    hass.data.setdefault(DOMAIN, {})
    
    host = entry.data[CONF_HOST]
    password = entry.data[CONF_PASSWORD]
    
    client = TendaI29Client(host, password)
    
    last_seen = {}  # mac -> (istante, dati)
    failures = 0

    async def async_update_data():
        """Recupera i client connessi, ignorando i buchi brevi dell'AP."""
        nonlocal failures
        devices = await hass.async_add_executor_job(client.get_connected_devices)
        now = monotonic()

        if devices is None:
            failures += 1
            if failures <= MAX_FAILURES and coordinator.data is not None:
                _LOGGER.debug("AP non raggiungibile (%s), mantengo i dati", failures)
                return coordinator.data
            raise UpdateFailed("L'access point non risponde alla richiesta dei client")

        failures = 0
        for mac, info in devices.items():
            last_seen[mac] = (now, info)

        # Un dispositivo e' disconnesso solo se manca da CONSIDER_HOME secondi
        for mac, (seen, _) in list(last_seen.items()):
            if now - seen > CONSIDER_HOME:
                del last_seen[mac]

        return {mac: info for mac, (_, info) in last_seen.items()}

    coordinator = DataUpdateCoordinator(
        hass,
        _LOGGER,
        config_entry=entry,
        name=f"Tenda i29 ({host})",
        update_method=async_update_data,
        update_interval=timedelta(seconds=60),
    )

    # Recupera i dati iniziali (non bloccare il setup se fallisce)
    await coordinator.async_refresh()

    # Salviamo i dati nell'istanza di HA
    hass.data[DOMAIN][entry.entry_id] = {
        "coordinator": coordinator,
        "client": client
    }

    # Invia la configurazione alle piattaforme
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True

async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Rimuove l'integrazione correttamente se eliminata dalla UI."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id)
    return unload_ok
