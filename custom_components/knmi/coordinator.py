"""DataUpdateCoordinator for knmi."""

import logging
from dataclasses import replace
from datetime import timedelta
from typing import Self

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_LATITUDE, CONF_LONGITUDE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from weerlive import Response, WeerliveApi

from .const import DOMAIN

_LOGGER: logging.Logger = logging.getLogger(__package__)


class KnmiDataUpdateCoordinator(DataUpdateCoordinator[Response]):
    """Class to manage fetching data from the API."""

    config_entry: ConfigEntry[Self]

    def __init__(
        self,
        hass: HomeAssistant,
        client: WeerliveApi,
        config_entry: ConfigEntry,
        update_interval: timedelta,
    ) -> None:
        """Initialize."""
        self.client = client

        super().__init__(
            hass=hass,
            logger=_LOGGER,
            name=DOMAIN,
            config_entry=config_entry,
            update_interval=update_interval,
        )

    async def _async_update_data(self) -> Response:
        """Update data via library."""
        latitude = self.config_entry.data.get(CONF_LATITUDE)
        longitude = self.config_entry.data.get(CONF_LONGITUDE)

        if latitude is None or longitude is None:
            raise UpdateFailed

        try:
            response = await self.client.latitude_longitude(latitude=float(latitude), longitude=float(longitude))
        except Exception as exception:
            _LOGGER.warning("Failed to update data: %s", exception)
            raise UpdateFailed from exception

        return self._keep_newest_live_data(response)

    def _keep_newest_live_data(self, response: Response) -> Response:
        """Keep the previous live data when the API returns an older live block.

        The API sometimes returns an old live block in an otherwise current response. Previous data with a timestamp
        in the future is always replaced, otherwise it would block all updates until that time.
        """
        if self.data is None:
            return response

        timestamp = response.live.timestamp
        previous_timestamp = self.data.live.timestamp

        if timestamp >= previous_timestamp or previous_timestamp > dt_util.utcnow().timestamp():
            return response

        _LOGGER.debug("Ignoring older live data from %s, keeping the data from %s", timestamp, previous_timestamp)
        return replace(response, live=self.data.live)
