const state = {
  map: null,
  centerMarker: null,
  radiusCircle: null,
  markers: [],
  infoWindow: null,
};

const elements = {
  form: document.querySelector("#search-form"),
  centerLat: document.querySelector("#center-lat"),
  centerLng: document.querySelector("#center-lng"),
  useLocation: document.querySelector("#use-location"),
  radius: document.querySelector("#radius"),
  radiusOutput: document.querySelector("#radius-output"),
  placeType: document.querySelector("#place-type"),
  coverageMode: document.querySelector("#coverage-mode"),
  queryDate: document.querySelector("#query-date"),
  queryTime: document.querySelector("#query-time"),
  timezoneNote: document.querySelector("#timezone-note"),
  status: document.querySelector("#status"),
  summary: document.querySelector("#results-summary"),
  results: document.querySelector("#results"),
  mapFallback: document.querySelector("#map-fallback"),
};

document.addEventListener("DOMContentLoaded", async () => {
  bindControls();
  setDefaultQueryDate();
  updateTimeControls();
  updateRadius();
  updateTimezoneNote();
  try {
    const config = await fetchJson("/api/config");
    if (!config.maps_enabled) {
      elements.mapFallback.hidden = false;
      setStatus("Add GOOGLE_MAPS_BROWSER_API_KEY to render the map.", true);
      return;
    }
    await loadGoogleMaps(config.google_maps_api_key);
    initMap();
    useBrowserLocation({ automatic: true });
  } catch (error) {
    elements.mapFallback.hidden = false;
    setStatus(error.message, true);
  }
});

function bindControls() {
  if (!navigator.geolocation) {
    elements.useLocation.disabled = true;
    elements.useLocation.title = "Browser location is not available.";
  }

  elements.useLocation.addEventListener("click", () => {
    useBrowserLocation({ automatic: false });
  });

  elements.radius.addEventListener("input", () => {
    updateRadius();
    drawRadius();
  });

  elements.centerLat.addEventListener("change", syncCenterFromInputs);
  elements.centerLng.addEventListener("change", syncCenterFromInputs);

  elements.queryTime.addEventListener("focus", selectCustomTime);
  elements.queryTime.addEventListener("input", selectCustomTime);

  document.querySelectorAll('input[name="time_preset"]').forEach((input) => {
    input.addEventListener("change", () => {
      updateTimeControls();
    });
  });

  elements.form.addEventListener("submit", async (event) => {
    event.preventDefault();
    await runSearch();
  });
}

function loadGoogleMaps(apiKey) {
  return new Promise((resolve, reject) => {
    if (window.google?.maps) {
      resolve();
      return;
    }
    window.initLateNightFoodMap = resolve;
    const script = document.createElement("script");
    script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(
      apiKey,
    )}&callback=initLateNightFoodMap`;
    script.async = true;
    script.defer = true;
    script.onerror = () => reject(new Error("Google Maps JavaScript API failed to load."));
    document.head.appendChild(script);
  });
}

function initMap() {
  const center = getCenter();
  state.map = new google.maps.Map(document.querySelector("#map"), {
    center,
    zoom: 14,
    clickableIcons: true,
    fullscreenControl: false,
    mapTypeControl: false,
    streetViewControl: false,
  });
  state.infoWindow = new google.maps.InfoWindow();
  state.centerMarker = new google.maps.Marker({
    position: center,
    map: state.map,
    draggable: true,
    title: "Search center",
  });

  state.centerMarker.addListener("dragend", () => {
    setCenterInputs(state.centerMarker.getPosition().toJSON());
    drawRadius();
  });

  state.map.addListener("click", (event) => {
    const position = event.latLng.toJSON();
    setCenterInputs(position);
    state.centerMarker.setPosition(position);
    state.map.panTo(position);
    drawRadius();
  });

  drawRadius();
}

function useBrowserLocation({ automatic }) {
  if (!navigator.geolocation) {
    if (!automatic) {
      setStatus("Browser location is not available.", true);
    }
    return;
  }

  elements.useLocation.disabled = true;
  if (!automatic) {
    setStatus("Requesting your current location...");
  }

  navigator.geolocation.getCurrentPosition(
    (position) => {
      const center = {
        lat: position.coords.latitude,
        lng: position.coords.longitude,
      };
      setSearchCenter(center, { zoom: 15 });
      elements.useLocation.disabled = false;
      setStatus(automatic ? "" : "Centered on your current location.");
    },
    (error) => {
      elements.useLocation.disabled = false;
      if (automatic) {
        return;
      }
      setStatus(locationErrorMessage(error), true);
    },
    {
      enableHighAccuracy: true,
      maximumAge: 300000,
      timeout: 10000,
    },
  );
}

async function runSearch() {
  const timeSelection = getTimeSelection();
  const body = {
    center_lat: Number(elements.centerLat.value),
    center_lng: Number(elements.centerLng.value),
    radius_meters: Number(elements.radius.value),
    place_type: elements.placeType.value,
    coverage_mode: elements.coverageMode.value,
    time_mode: timeSelection.timeMode,
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
  };

  if (timeSelection.timeMode === "custom") {
    body.query_time = timeSelection.queryTime;
    body.query_date = elements.queryDate.value;
  }

  setLoading(true);
  setStatus("Searching Google Places...");
  elements.summary.textContent = "";
  elements.results.replaceChildren();
  clearMarkers();

  try {
    const response = await fetchJson("/api/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    renderResults(response);
    setStatus("");
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    setLoading(false);
  }
}

function renderResults(response) {
  const coverageLabel =
    response.coverage_mode === "five_point" ? "five-point coverage" : "single-center";
  elements.summary.textContent =
    `${response.open_count} open of ${response.deduped_candidate_count} candidates ` +
    `(${response.raw_candidate_count} raw, ${coverageLabel})`;
  if (!response.results.length) {
    const empty = document.createElement("p");
    empty.className = "status";
    empty.textContent = "No open places matched this search.";
    elements.results.append(empty);
    return;
  }

  const bounds = new google.maps.LatLngBounds();
  bounds.extend(getCenter());

  response.results.forEach((place, index) => {
    const position = { lat: place.lat, lng: place.lng };
    const marker = new google.maps.Marker({
      position,
      map: state.map,
      title: place.name,
      label: String(index + 1),
    });
    marker.addListener("click", () => selectPlace(place, marker));
    state.markers.push(marker);
    bounds.extend(position);

    const card = createResultCard(place, index);
    card.addEventListener("click", () => selectPlace(place, marker, card));
    elements.results.append(card);
  });

  if (state.map) {
    state.map.fitBounds(bounds, 72);
  }
}

function createResultCard(place, index) {
  const card = document.createElement("button");
  card.type = "button";
  card.className = "result-card";
  card.dataset.placeId = place.place_id;

  const title = document.createElement("h2");
  title.textContent = `${index + 1}. ${place.name}`;

  const address = document.createElement("p");
  address.textContent = place.address || "Address unavailable";

  const meta = document.createElement("div");
  meta.className = "result-meta";
  [
    "Open",
    place.closing_time ? `Closes ${place.closing_time}` : "Closing time unavailable",
    place.minutes_until_close === null ? null : `${place.minutes_until_close} min left`,
    place.open_after_23 ? "Open after 23:00" : null,
    place.open_after_midnight ? "After midnight" : null,
    `${place.distance_meters} m`,
    place.place_type.replaceAll("_", " "),
  ].forEach((value) => {
    if (!value) return;
    const pill = document.createElement("span");
    pill.className = "pill";
    if (value === "After midnight") {
      pill.classList.add("midnight");
    }
    pill.textContent = value;
    meta.append(pill);
  });

  card.append(title, address, meta);
  return card;
}

function selectPlace(place, marker, card = null) {
  document.querySelectorAll(".result-card").forEach((item) => item.classList.remove("active"));
  const selectedCard = card || document.querySelector(`[data-place-id="${place.place_id}"]`);
  selectedCard?.classList.add("active");

  const content = `
    <strong>${escapeHtml(place.name)}</strong><br>
    ${escapeHtml(place.address || "Address unavailable")}<br>
    ${escapeHtml(place.closing_time ? `Closes ${place.closing_time}` : "Closing time unavailable")}
  `;
  state.infoWindow.setContent(content);
  state.infoWindow.open({ map: state.map, anchor: marker });
  state.map.panTo(marker.getPosition());
}

async function fetchJson(url, options = {}) {
  const response = await fetch(url, options);
  let payload = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  if (!response.ok) {
    const detail = payload?.detail || `Request failed with HTTP ${response.status}`;
    throw new Error(detail);
  }
  return payload;
}

function syncCenterFromInputs() {
  setSearchCenter(getCenter());
}

function drawRadius() {
  if (!state.map) return;
  const center = getCenter();
  if (!state.radiusCircle) {
    state.radiusCircle = new google.maps.Circle({
      map: state.map,
      center,
      radius: Number(elements.radius.value),
      fillColor: "#0f766e",
      fillOpacity: 0.08,
      strokeColor: "#0f766e",
      strokeOpacity: 0.7,
      strokeWeight: 2,
    });
    return;
  }
  state.radiusCircle.setCenter(center);
  state.radiusCircle.setRadius(Number(elements.radius.value));
}

function clearMarkers() {
  state.markers.forEach((marker) => marker.setMap(null));
  state.markers = [];
  state.infoWindow?.close();
}

function getCenter() {
  return {
    lat: Number(elements.centerLat.value),
    lng: Number(elements.centerLng.value),
  };
}

function setCenterInputs(position) {
  elements.centerLat.value = position.lat.toFixed(6);
  elements.centerLng.value = position.lng.toFixed(6);
}

function setSearchCenter(position, options = {}) {
  setCenterInputs(position);
  if (state.centerMarker) {
    state.centerMarker.setPosition(position);
  }
  if (state.map) {
    state.map.panTo(position);
    if (options.zoom) {
      state.map.setZoom(options.zoom);
    }
  }
  drawRadius();
}

function locationErrorMessage(error) {
  if (error.code === error.PERMISSION_DENIED) {
    return "Location permission was denied. You can still enter coordinates or click the map.";
  }
  if (error.code === error.POSITION_UNAVAILABLE) {
    return "Current location is unavailable. You can still enter coordinates or click the map.";
  }
  if (error.code === error.TIMEOUT) {
    return "Location request timed out. You can still enter coordinates or click the map.";
  }
  return "Could not read your current location.";
}

function getTimeSelection() {
  const preset = document.querySelector('input[name="time_preset"]:checked').value;
  if (preset === "now") {
    return { timeMode: "now", queryTime: null };
  }
  if (preset === "custom") {
    return { timeMode: "custom", queryTime: elements.queryTime.value };
  }
  return { timeMode: "custom", queryTime: preset };
}

function updateTimeControls() {
  const preset = document.querySelector('input[name="time_preset"]:checked').value;
  elements.queryTime.closest(".custom-time-field").classList.toggle("active", preset === "custom");
}

function selectCustomTime() {
  const customRadio = document.querySelector('input[name="time_preset"][value="custom"]');
  if (!customRadio.checked) {
    customRadio.checked = true;
    updateTimeControls();
  }
}

function setDefaultQueryDate() {
  const now = new Date();
  const localDate = new Date(now.getTime() - now.getTimezoneOffset() * 60000);
  elements.queryDate.value = localDate.toISOString().slice(0, 10);
}

function updateTimezoneNote() {
  const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  elements.timezoneNote.textContent =
    `Preset and custom times use the selected date plus browser timezone: ${timezone}.`;
}

function updateRadius() {
  elements.radiusOutput.value = `${elements.radius.value} m`;
  elements.radiusOutput.textContent = `${elements.radius.value} m`;
}

function setStatus(message, isError = false) {
  elements.status.textContent = message;
  elements.status.classList.toggle("error", isError);
}

function setLoading(isLoading) {
  elements.form.querySelector("button").disabled = isLoading;
}

function escapeHtml(value) {
  const div = document.createElement("div");
  div.textContent = value;
  return div.innerHTML;
}
