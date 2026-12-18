(function () {
    const root = document.documentElement;
    const savedTheme = localStorage.getItem("cleancampus-theme");
    if (savedTheme === "dark") {
        root.setAttribute("data-theme", "dark");
    }

    function getCsrfToken() {
        const meta = document.querySelector('meta[name="csrf-token"]');
        return meta ? meta.getAttribute("content") : "";
    }

    if ("serviceWorker" in navigator) {
        navigator.serviceWorker.register("/sw.js").catch(() => {});
    }

    let deferredPrompt = null;
    const installBtn = document.querySelector("[data-install-pwa]");
    window.addEventListener("beforeinstallprompt", function (e) {
        e.preventDefault();
        deferredPrompt = e;
        if (installBtn) {
            installBtn.style.display = "inline-flex";
        }
    });

    if (installBtn) {
        installBtn.addEventListener("click", function () {
            if (!deferredPrompt) return;
            deferredPrompt.prompt();
            deferredPrompt.userChoice.finally(() => {
                deferredPrompt = null;
                installBtn.style.display = "none";
            });
        });
    }

    document.addEventListener("click", function (e) {
        const menuBtn = e.target.closest("[data-toggle-menu]");
        if (menuBtn) {
            const nav = document.getElementById("nav-collapse");
            if (nav) nav.classList.toggle("open");
            return;
        }

        const themeBtn = e.target.closest("[data-toggle-theme]");
        if (themeBtn) {
            const isDark = root.getAttribute("data-theme") === "dark";
            const next = isDark ? "light" : "dark";
            if (next === "dark") {
                root.setAttribute("data-theme", "dark");
            } else {
                root.removeAttribute("data-theme");
            }
            localStorage.setItem("cleancampus-theme", next);
            return;
        }

        const closeFlash = e.target.closest("[data-close-flash]");
        if (closeFlash) {
            closeFlash.parentElement.remove();
            return;
        }

        const upvoteBtn = e.target.closest("[data-upvote-id]");
        if (upvoteBtn) {
            const id = upvoteBtn.getAttribute("data-upvote-id");
            fetch(`/api/reports/${encodeURIComponent(id)}/upvote`, {
                method: "POST",
                headers: { "X-CSRF-Token": getCsrfToken() },
            })
                .then((res) => {
                    if (res.status === 404 || res.status === 401 || res.status === 403) {
                        window.location.href = "/auth/login";
                        return null;
                    }
                    return res.json();
                })
                .then((data) => {
                    if (!data) return;
                    const countEl = upvoteBtn.querySelector("[data-upvote-count]");
                    if (countEl && typeof data.upvotes === "number") {
                        countEl.textContent = data.upvotes;
                    }
                    if (data.already_voted) {
                        upvoteBtn.title = "You already confirmed this issue";
                    }
                })
                .catch(() => {});
        }
    });
})();
