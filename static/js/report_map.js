(function () {
    const mapEl = document.getElementById("report-picker-map");
    if (!mapEl) return;

    const defaultLat = parseFloat(mapEl.dataset.defaultLat || "19.118187");
    const defaultLng = parseFloat(mapEl.dataset.defaultLng || "74.174388");
    const campusName = mapEl.dataset.campusName || "College Campus";

    const latInput = document.getElementById("latitude");
    const lngInput = document.getElementById("longitude");
    const accInput = document.getElementById("location_accuracy");
    const srcInput = document.getElementById("location_source");
    const gpsStatusEl = document.getElementById("gps-status-text");
    const gpsBtn = document.getElementById("btn-detect-gps");
    const useCampusBtn = document.getElementById("btn-use-campus");

    const cameraInput = document.getElementById("camera-input");
    const fileInput = document.getElementById("image-input");
    const uploadZone = document.getElementById("upload-zone");
    const previewImg = document.getElementById("image-preview");
    const clearPhotoBtn = document.getElementById("btn-clear-photo");
    const submitBtn = document.getElementById("btn-submit-report");
    const reportForm = uploadZone ? uploadZone.closest("form") : null;

    function getCsrfToken() {
        const meta = document.querySelector('meta[name="csrf-token"]');
        return meta ? meta.getAttribute("content") : "";
    }

    const map = L.map("report-picker-map").setView([defaultLat, defaultLng], 17);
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

    let marker = null;
    let accuracyCircle = null;

    function setPin(lat, lng, accuracy, sourceLabel, sourceCode) {
        latInput.value = lat.toFixed(6);
        lngInput.value = lng.toFixed(6);
        if (accuracy) accInput.value = Math.round(accuracy);
        srcInput.value = sourceCode;

        if (marker) {
            marker.setLatLng([lat, lng]);
        } else {
            marker = L.marker([lat, lng], { draggable: true }).addTo(map);
            marker.on("dragend", function (ev) {
                const pos = ev.target.getLatLng();
                setPin(pos.lat, pos.lng, null, "Adjusted manually on map", "manual");
            });
        }

        if (accuracyCircle) {
            map.removeLayer(accuracyCircle);
            accuracyCircle = null;
        }
        if (accuracy && accuracy < 500) {
            accuracyCircle = L.circle([lat, lng], {
                radius: accuracy,
                color: "#059669",
                fillColor: "#10b981",
                fillOpacity: 0.14,
            }).addTo(map);
        }

        map.setView([lat, lng], 18);
        gpsStatusEl.textContent = "";
        const strong = document.createElement("strong");
        strong.textContent = `Location locked (${sourceLabel}): `;
        gpsStatusEl.appendChild(strong);
        gpsStatusEl.appendChild(
            document.createTextNode(
                `${lat.toFixed(5)}, ${lng.toFixed(5)}` + (accuracy ? ` (±${Math.round(accuracy)}m)` : "")
            )
        );
    }

    function captureLiveGPS(triggerReason) {
        if (!navigator.geolocation) {
            setPin(defaultLat, defaultLng, null, campusName + " (Drag to adjust)", "manual");
            return;
        }
        gpsStatusEl.textContent = `${triggerReason} — capturing your live GPS coordinates...`;
        navigator.geolocation.getCurrentPosition(
            function (pos) {
                setPin(pos.coords.latitude, pos.coords.longitude, pos.coords.accuracy, "Live GPS", "gps");
            },
            function () {
                if (!latInput.value) {
                    setPin(defaultLat, defaultLng, null, campusName + " (Drag to adjust)", "manual");
                }
            },
            { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 }
        );
    }

    map.on("click", function (e) {
        setPin(e.latlng.lat, e.latlng.lng, null, "Pinned on map", "manual");
    });

    if (useCampusBtn) {
        useCampusBtn.addEventListener("click", function () {
            setPin(defaultLat, defaultLng, null, campusName + " (Campus Pin)", "manual");
        });
    }

    if (gpsBtn) {
        gpsBtn.addEventListener("click", function () {
            captureLiveGPS("Refreshing GPS");
        });
    }

    function handleSelectedFile(file) {
        if (!file) return;
        const reader = new FileReader();
        reader.onload = function (ev) {
            previewImg.src = ev.target.result;
            previewImg.style.display = "block";
            if (clearPhotoBtn) clearPhotoBtn.style.display = "inline-flex";
        };
        reader.readAsDataURL(file);

        const isAuthed = mapEl.dataset.authed === "1";
        if (!isAuthed) {
            captureLiveGPS("Photo attached");
            return;
        }

        const fd = new FormData();
        fd.append("image", file);
        fetch("/api/exif-gps", {
            method: "POST",
            headers: { "X-CSRF-Token": getCsrfToken() },
            body: fd,
        })
            .then((res) => (res.ok ? res.json() : { found: false }))
            .then((data) => {
                if (data.found) {
                    setPin(data.latitude, data.longitude, null, "Photo EXIF GPS", "exif");
                } else {
                    captureLiveGPS("Photo attached");
                }
            })
            .catch(() => {
                captureLiveGPS("Photo attached");
            });
    }

    if (cameraInput) {
        cameraInput.addEventListener("click", function () {
            if (!latInput.value) {
                captureLiveGPS("Camera opened");
            }
        });
        cameraInput.addEventListener("change", function () {
            if (cameraInput.files && cameraInput.files[0]) {
                const dt = new DataTransfer();
                dt.items.add(cameraInput.files[0]);
                fileInput.files = dt.files;
                handleSelectedFile(cameraInput.files[0]);
            }
        });
    }

    if (fileInput) {
        fileInput.addEventListener("change", function () {
            if (fileInput.files && fileInput.files[0]) {
                handleSelectedFile(fileInput.files[0]);
            }
        });
    }

    if (uploadZone) {
        uploadZone.addEventListener("dragover", function (e) {
            e.preventDefault();
            uploadZone.classList.add("dragover");
        });
        uploadZone.addEventListener("dragleave", function () {
            uploadZone.classList.remove("dragover");
        });
        uploadZone.addEventListener("drop", function (e) {
            e.preventDefault();
            uploadZone.classList.remove("dragover");
            if (e.dataTransfer.files && e.dataTransfer.files[0]) {
                const dt = new DataTransfer();
                dt.items.add(e.dataTransfer.files[0]);
                fileInput.files = dt.files;
                handleSelectedFile(e.dataTransfer.files[0]);
            }
        });
    }

    if (clearPhotoBtn) {
        clearPhotoBtn.addEventListener("click", function () {
            if (fileInput) fileInput.value = "";
            if (cameraInput) cameraInput.value = "";
            if (previewImg) {
                previewImg.src = "";
                previewImg.style.display = "none";
            }
            clearPhotoBtn.style.display = "none";
        });
    }

    if (reportForm && submitBtn) {
        reportForm.addEventListener("submit", function () {
            submitBtn.disabled = true;
            submitBtn.textContent = "Submitting report...";
        });
    }

    captureLiveGPS("Initializing");
})();
