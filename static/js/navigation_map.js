(function () {
    const mapEl = document.getElementById("cleanup-nav-map");
    if (!mapEl) return;

    const defaultLat = parseFloat(mapEl.dataset.defaultLat || "19.118187");
    const defaultLng = parseFloat(mapEl.dataset.defaultLng || "74.174388");
    const campusName = mapEl.dataset.campusName || "College Campus";
    const spotsContainer = document.getElementById("spots-sidebar");
    const navBanner = document.getElementById("nav-route-banner");
    const locateBtn = document.getElementById("btn-locate-me");
    const statusFilter = document.getElementById("map-status-filter");

    function escapeHtml(str) {
        return String(str == null ? "" : str)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    }

    const map = L.map("cleanup-nav-map").setView([defaultLat, defaultLng], 17);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution: "&copy; OpenStreetMap contributors",
    }).addTo(map);

    L.circle([defaultLat, defaultLng], {
        radius: 180,
        color: "#717c4b",
        fillColor: "#717c4b",
        fillOpacity: 0.08,
        weight: 1.5,
        dashArray: "5, 5",
    }).addTo(map);

    const campusHubIcon = L.divIcon({
        className: "cc-pin",
        html: `<div style="padding:3px 9px;border-radius:999px;background:#4f5d32;color:#fff;font-size:11px;font-weight:800;white-space:nowrap;border:2px solid #fff;box-shadow:0 2px 8px rgba(0,0,0,0.35);">College Campus</div>`,
        iconSize: [96, 24],
        iconAnchor: [48, 12],
    });
    const campusHubMarker = L.marker([defaultLat, defaultLng], { icon: campusHubIcon }).addTo(map);
    const campusPop = document.createElement("strong");
    campusPop.textContent = campusName;
    campusHubMarker.bindPopup(campusPop);

    let markersLayer = L.layerGroup().addTo(map);
    let routeLayer = L.layerGroup().addTo(map);
    let userMarker = null;
    let userPos = null;
    let currentReports = [];

    const STATUS_COLORS = {
        Pending: "#b45309",
        Assigned: "#0369a1",
        "In Progress": "#6d28d9",
        Resolved: "#717c4b",
        Rejected: "#dc2626",
    };

    function markerIcon(color) {
        return L.divIcon({
            className: "cc-pin",
            html: `<div style="width:18px;height:18px;border-radius:50%;background:${escapeHtml(color)};border:3px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,0.4);"></div>`,
            iconSize: [18, 18],
            iconAnchor: [9, 9],
        });
    }

    function haversineMeters(lat1, lng1, lat2, lng2) {
        const R = 6371000;
        const p1 = (lat1 * Math.PI) / 180;
        const p2 = (lat2 * Math.PI) / 180;
        const dp = ((lat2 - lat1) * Math.PI) / 180;
        const dl = ((lng2 - lng1) * Math.PI) / 180;
        const a = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
        return 2 * R * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
    }

    function setBanner(titleText, subText, gmapsUrl) {
        navBanner.textContent = "";
        const wrap = document.createElement("div");
        const strong = document.createElement("strong");
        strong.textContent = titleText;
        wrap.appendChild(strong);
        wrap.appendChild(document.createElement("br"));
        const span = document.createElement("span");
        span.className = "muted";
        span.textContent = subText;
        wrap.appendChild(span);
        navBanner.appendChild(wrap);

        if (gmapsUrl) {
            const link = document.createElement("a");
            link.className = "btn btn-sm btn-primary";
            link.href = gmapsUrl;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            link.textContent = "Open in Google Maps";
            navBanner.appendChild(link);
        }
    }

    function navigateToReport(rep) {
        routeLayer.clearLayers();
        const lat = Number(rep.latitude);
        const lng = Number(rep.longitude);
        if (!Number.isFinite(lat) || !Number.isFinite(lng)) return;

        const gmapsUrl = `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(lat + "," + lng)}&travelmode=walking`;

        if (!userPos) {
            map.setView([lat, lng], 18);
            setBanner(
                `Selected: ${rep.ticket_code} (${rep.area})`,
                "Enable live GPS ('My GPS') to draw the walking route from you, or open Google Maps.",
                gmapsUrl
            );
            return;
        }

        const directDist = Math.round(haversineMeters(userPos.lat, userPos.lng, lat, lng));
        const directMin = Math.max(1, Math.round(directDist / 75));
        const osrmUrl = `https://router.project-osrm.org/route/v1/foot/${userPos.lng},${userPos.lat};${lng},${lat}?overview=full&geometries=geojson`;

        fetch(osrmUrl)
            .then((r) => r.json())
            .then((data) => {
                if (data.routes && data.routes[0]) {
                    const route = data.routes[0];
                    const dist = Math.round(route.distance);
                    const mins = Math.max(1, Math.round(route.duration / 60));
                    const geo = L.geoJSON(route.geometry, {
                        style: { color: "#0284c7", weight: 5, opacity: 0.85 },
                    }).addTo(routeLayer);
                    map.fitBounds(geo.getBounds(), { padding: [40, 40] });
                    setBanner(
                        `Navigating to ${rep.ticket_code} (${rep.area})`,
                        `Walking distance: ${dist} m (~${mins} min walk)`,
                        gmapsUrl
                    );
                } else {
                    throw new Error("No OSRM route");
                }
            })
            .catch(() => {
                const line = L.polyline(
                    [
                        [userPos.lat, userPos.lng],
                        [lat, lng],
                    ],
                    { color: "#0284c7", weight: 4, dashArray: "8, 8" }
                ).addTo(routeLayer);
                map.fitBounds(line.getBounds(), { padding: [40, 40] });
                setBanner(
                    `Direct guidance to ${rep.ticket_code} (${rep.area})`,
                    `Approx. distance: ${directDist} m (~${directMin} min walk)`,
                    gmapsUrl
                );
            });
    }

    function renderReports() {
        markersLayer.clearLayers();
        spotsContainer.textContent = "";

        const filterVal = statusFilter ? statusFilter.value : "OPEN";
        let list = currentReports.filter((r) => {
            if (!Number.isFinite(Number(r.latitude)) || !Number.isFinite(Number(r.longitude))) return false;
            if (filterVal === "OPEN") return ["Pending", "Assigned", "In Progress"].includes(r.status);
            if (filterVal === "ALL") return true;
            return r.status === filterVal;
        });

        if (userPos) {
            list = list.map((r) => {
                const d = Math.round(haversineMeters(userPos.lat, userPos.lng, Number(r.latitude), Number(r.longitude)));
                return Object.assign({}, r, { distance_m: d, walk_min: Math.max(1, Math.round(d / 75)) });
            });
            list.sort((a, b) => a.distance_m - b.distance_m);
        }

        const nearestOpen = userPos ? list.find((r) => ["Pending", "Assigned", "In Progress"].includes(r.status)) : null;
        if (nearestOpen) {
            navBanner.textContent = "";
            const info = document.createElement("span");
            info.textContent = `Live GPS active · Nearest open spot: ${nearestOpen.area} (${nearestOpen.distance_m}m)`;
            navBanner.appendChild(info);
            const quickBtn = document.createElement("button");
            quickBtn.type = "button";
            quickBtn.className = "btn btn-sm btn-primary";
            quickBtn.textContent = "Route Nearest";
            quickBtn.addEventListener("click", () => navigateToReport(nearestOpen));
            navBanner.appendChild(quickBtn);
        }

        if (list.length === 0) {
            const empty = document.createElement("div");
            empty.className = "card muted";
            empty.textContent = "No geo-tagged reports match this filter.";
            spotsContainer.appendChild(empty);
            return;
        }

        const bounds = [];
        list.forEach((rep) => {
            const lat = Number(rep.latitude);
            const lng = Number(rep.longitude);
            bounds.push([lat, lng]);
            const color = STATUS_COLORS[rep.status] || "#059669";
            const gmapsUrl = `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(lat + "," + lng)}&travelmode=walking`;
            const safeImg = rep.image_url && rep.image_url.startsWith("/static/uploads/") ? rep.image_url : "";

            const m = L.marker([lat, lng], { icon: markerIcon(color) }).addTo(markersLayer);
            const descShort = String(rep.description || "").slice(0, 110);
            m.bindPopup(`
                <div style="min-width:210px">
                    <strong>${escapeHtml(rep.ticket_code)} · ${escapeHtml(rep.area)}</strong><br>
                    <small>${escapeHtml(rep.category)} (${escapeHtml(rep.severity)}) · <b>${escapeHtml(rep.status)}</b></small>
                    <p style="margin:6px 0;font-size:12px">${escapeHtml(descShort)}</p>
                    ${safeImg ? `<img src="${escapeHtml(safeImg)}" style="width:100%;max-height:110px;object-fit:cover;border-radius:6px;margin-bottom:6px">` : ""}
                    <div style="display:flex;gap:6px;flex-wrap:wrap">
                        <a href="/reports/${Number(rep.id)}">Details</a> ·
                        <a href="${escapeHtml(gmapsUrl)}" target="_blank" rel="noopener noreferrer">Google Maps</a>
                    </div>
                </div>
            `);
            m.on("click", () => navigateToReport(rep));

            const card = document.createElement("div");
            card.className = "spot-item";
            const badgeClass = String(rep.status || "").toLowerCase().replace(/\s+/g, "-");
            const descCard = String(rep.description || "");
            card.innerHTML = `
                <div class="flex-between">
                    <strong>${escapeHtml(rep.ticket_code)} · ${escapeHtml(rep.area)}</strong>
                    <span class="badge badge-${escapeHtml(badgeClass)}">${escapeHtml(rep.status)}</span>
                </div>
                <div class="muted" style="font-size:0.8rem;margin:4px 0;">
                    ${escapeHtml(rep.category)} · <b>${escapeHtml(rep.severity)}</b>
                    ${rep.distance_m !== undefined ? ` · <strong>${Number(rep.distance_m)}m</strong> (~${Number(rep.walk_min)} min)` : ""}
                </div>
                <div style="font-size:0.85rem;margin-bottom:8px;">${escapeHtml(descCard.slice(0, 95))}${descCard.length > 95 ? "..." : ""}</div>
                <div class="flex-wrap">
                    <button type="button" class="btn btn-sm btn-info" data-nav-btn>Navigate Here</button>
                    <a class="btn btn-sm btn-outline" href="${escapeHtml(gmapsUrl)}" target="_blank" rel="noopener noreferrer">Google Maps</a>
                    <a class="btn btn-sm btn-outline" href="/reports/${Number(rep.id)}">View</a>
                </div>
            `;
            card.querySelector("[data-nav-btn]").addEventListener("click", function (ev) {
                ev.stopPropagation();
                document.querySelectorAll(".spot-item").forEach((el) => el.classList.remove("active"));
                card.classList.add("active");
                navigateToReport(rep);
                m.openPopup();
            });
            card.addEventListener("click", function () {
                map.setView([lat, lng], 18);
                m.openPopup();
            });
            spotsContainer.appendChild(card);
        });

        if (userPos) {
            bounds.push([userPos.lat, userPos.lng]);
        }
        if (bounds.length > 1) {
            map.fitBounds(bounds, { padding: [35, 35], maxZoom: 18 });
        }
    }

    function updateUserLocation() {
        if (!navigator.geolocation) {
            navBanner.textContent = "Geolocation is not supported by your browser.";
            return;
        }
        navigator.geolocation.getCurrentPosition(
            function (pos) {
                userPos = { lat: pos.coords.latitude, lng: pos.coords.longitude };
                if (userMarker) {
                    userMarker.setLatLng([userPos.lat, userPos.lng]);
                } else {
                    userMarker = L.circleMarker([userPos.lat, userPos.lng], {
                        radius: 9,
                        color: "#ffffff",
                        weight: 3,
                        fillColor: "#0ea5e9",
                        fillOpacity: 1,
                    })
                        .addTo(map)
                        .bindPopup("You are here (Live GPS)");
                }
                navBanner.textContent = "Live GPS active — spots sorted nearest-first. Tap Navigate Here on any spot.";
                renderReports();
            },
            function () {
                navBanner.textContent = "Enable location permission to sort spots by distance and draw walking routes.";
            },
            { enableHighAccuracy: true, timeout: 10000 }
        );
    }

    const embeddedEl = document.getElementById("map-reports-data");
    if (embeddedEl) {
        try {
            currentReports = JSON.parse(embeddedEl.textContent || "[]");
        } catch (_e) {
            currentReports = [];
        }
    }
    renderReports();
    updateUserLocation();

    if (locateBtn) locateBtn.addEventListener("click", updateUserLocation);
    if (statusFilter) statusFilter.addEventListener("change", renderReports);
})();
