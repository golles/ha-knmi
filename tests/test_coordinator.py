"""Test for data update coordinator."""

from dataclasses import replace
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry, load_fixture

from custom_components.knmi.const import DOMAIN
from custom_components.knmi.coordinator import KnmiDataUpdateCoordinator
from weerlive import Response

from . import get_mock_config_data, get_mock_config_entry


async def test_async_update_data_success(hass: HomeAssistant, mock_weerlive_client: AsyncMock) -> None:
    """Test successful data update."""
    coordinator = KnmiDataUpdateCoordinator(
        hass=hass,
        client=mock_weerlive_client,
        config_entry=get_mock_config_entry(),
        update_interval=timedelta(minutes=5),
    )
    coordinator.config_entry = get_mock_config_entry()
    result = await coordinator._async_update_data()  # pylint: disable=protected-access
    assert isinstance(result, AsyncMock)
    mock_weerlive_client.latitude_longitude.assert_awaited_once_with(
        latitude=get_mock_config_data()["latitude"],
        longitude=get_mock_config_data()["longitude"],
    )


@pytest.mark.parametrize("missing_key", ["latitude", "longitude"])
async def test_async_update_data_missing_coordinates(hass: HomeAssistant, mock_weerlive_client: AsyncMock, missing_key: str) -> None:
    """Test missing coordinates."""
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        entry_id="test_entry",
        data={
            "latitude": 52.354 if missing_key != "latitude" else None,
            "longitude": 4.763 if missing_key != "longitude" else None,
        },
    )
    coordinator = KnmiDataUpdateCoordinator(
        hass=hass,
        client=mock_weerlive_client,
        config_entry=config_entry,
        update_interval=timedelta(minutes=5),
    )
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()  # pylint: disable=protected-access


async def test_async_update_data_api_failure(hass: HomeAssistant, mock_weerlive_client: AsyncMock) -> None:
    """Test API failure."""
    mock_weerlive_client.latitude_longitude.side_effect = Exception("API error")
    coordinator = KnmiDataUpdateCoordinator(
        hass=hass,
        client=mock_weerlive_client,
        config_entry=get_mock_config_entry(),
        update_interval=timedelta(minutes=5),
    )
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()  # pylint: disable=protected-access


def get_response(live_age: timedelta, temperature: float, remaining_requests: int) -> Response:
    """Get a response with live data of the given age."""
    response = Response.from_json(load_fixture("response.json"))
    timestamp = int((dt_util.utcnow() - live_age).timestamp())
    return replace(
        response,
        live=replace(response.live, timestamp=timestamp, temperature=temperature),
        api=replace(response.api, remaining_requests=remaining_requests),
    )


@pytest.mark.parametrize(
    ("previous_age", "new_age", "expected_temperature"),
    [
        pytest.param(timedelta(minutes=10), timedelta(0), 11.5, id="newer"),
        pytest.param(timedelta(minutes=10), timedelta(hours=36), 8.9, id="much older"),
        pytest.param(timedelta(minutes=10), timedelta(minutes=20), 8.9, id="slightly older"),
        pytest.param(timedelta(hours=36), timedelta(hours=36), 11.5, id="same age"),
        pytest.param(timedelta(hours=36), timedelta(hours=5), 11.5, id="old but newer"),
        pytest.param(timedelta(days=-1), timedelta(0), 11.5, id="previous in the future"),
    ],
)
@pytest.mark.freeze_time("2026-12-26 18:00:00+00:00")
async def test_older_live_data(
    hass: HomeAssistant,
    mock_weerlive_client: AsyncMock,
    previous_age: timedelta,
    new_age: timedelta,
    expected_temperature: float,
) -> None:
    """Test that older live data is ignored, while the rest of the response is used."""
    coordinator = KnmiDataUpdateCoordinator(
        hass=hass,
        client=mock_weerlive_client,
        config_entry=get_mock_config_entry(),
        update_interval=timedelta(minutes=5),
    )

    # Without previous data the first response is always used, whatever its age.
    mock_weerlive_client.latitude_longitude.return_value = get_response(previous_age, 8.9, 200)
    await coordinator.async_refresh()
    assert coordinator.last_update_success
    assert coordinator.data.live.temperature == 8.9

    mock_weerlive_client.latitude_longitude.return_value = get_response(new_age, 11.5, 199)
    await coordinator.async_refresh()
    assert coordinator.last_update_success
    assert coordinator.data.live.temperature == expected_temperature
    assert coordinator.data.api.remaining_requests == 199
