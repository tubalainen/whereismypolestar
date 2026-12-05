// Draws the sea route, the estimated position of the car and the likely ship's last
// known position on an OpenStreetMap map (Leaflet). Data comes from #map-data, with its
// texts already in the page's language (data.labels).
(function () {
  "use strict";
  var el = document.getElementById("route-map");
  var raw = document.getElementById("map-data");
  if (!el || !raw || typeof L === "undefined") return;
  var data = JSON.parse(raw.textContent);
  var labels = data.labels;

  var map = L.map(el, { scrollWheelZoom: false, worldCopyJump: true, attributionControl: true });
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 8,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(map);

  var css = getComputedStyle(document.documentElement);
  var accent = css.getPropertyValue("--accent").trim() || "#c8a45a";
  var fg = css.getPropertyValue("--fg").trim() || "#101010";

  var todo = L.polyline(data.routeTodo, { color: fg, weight: 2, opacity: 0.45, dashArray: "4 6" }).addTo(map);
  L.polyline(data.routeDone, { color: accent, weight: 3, opacity: 0.9 }).addTo(map);

  L.circleMarker(data.start, { radius: 4, color: fg, weight: 2, fillOpacity: 0 })
    .bindTooltip(data.startLabel).addTo(map);
  L.circleMarker(data.end, { radius: 4, color: fg, weight: 2, fillOpacity: 0 })
    .bindTooltip(labels.end).addTo(map);

  var label = data.stage === "before" ? labels.before
    : data.stage === "after" ? labels.after
    : labels.at_sea;
  L.circleMarker(data.estimated, {
    radius: 8, color: accent, weight: 2, fillColor: accent, fillOpacity: 0.85, className: "est-marker",
  }).bindTooltip(label, { permanent: false }).addTo(map);

  var bounds = L.latLngBounds(data.routeDone.concat(data.routeTodo));
  if (data.ship) {
    var link = document.createElement("a");
    link.href = data.ship.url;
    link.target = "_blank";
    link.rel = "noopener";
    link.textContent = labels.open_vesselfinder;
    var box = document.createElement("div");
    var name = document.createElement("strong");
    name.textContent = data.ship.name;
    box.appendChild(name);
    box.appendChild(document.createElement("br"));
    box.appendChild(link);
    L.circleMarker([data.ship.lat, data.ship.lon], {
      radius: 7, color: fg, weight: 2, fillColor: "#ffffff", fillOpacity: 0.9,
    }).bindPopup(box).addTo(map);
    bounds.extend([data.ship.lat, data.ship.lon]);
  }
  (data.others || []).forEach(function (o) {
    var a = document.createElement("a");
    a.href = o.url;
    a.target = "_blank";
    a.rel = "noopener";
    a.textContent = labels.on_vesselfinder.replace("{name}", o.name);
    L.circleMarker([o.lat, o.lon], {
      radius: 5, color: fg, weight: 1, fillColor: fg, fillOpacity: 0.35,
    }).bindPopup(a).addTo(map);
    bounds.extend([o.lat, o.lon]);
  });
  map.fitBounds(bounds, { padding: [16, 16] });
  todo.bringToBack();
})();
